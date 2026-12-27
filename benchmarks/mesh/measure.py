# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow", "playwright==1.60.0", "scipy", "websockets"]
# ///
r"""Measure the 3D apps, all in the same way, on the images that headless Chromium draws.

Run each app's `setup.sh` first. For each app and each size, on a new server:

- **open:** from the opening of the page to the pipe, the first time, then again;
- **size:** from the choice of the size to the pipe, the first time, then again;
- **step:** from a change of "Step" to its image, for jumps of 5 steps or more, then deformed;
- **fast:** how many of the 20 steps show while "Step" goes from 0 to 20 in two seconds;
- **turn:** the images per second while the mouse drags the pipe, and the time of one move;
- **bytes:** what the browser and the server exchange for each of these;
- **page:** the memory that the page adds to Chromium, once all this is done;
- **server:** its memory and its CPU time, for one page then for ten that turn and change the step.

The times come from the frames of Chromium's screencast. Each frame has the time when it was drawn,
and the script looks at the 3D view alone, once the action is over: this work would slow the page
down. `baseline.py` gives what the same script reads for a page that only draws.

    uv run measure.py --apps apps/composeui apps/trame --sizes Small Large --output results.json
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import io
import itertools
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from acceptance import LOAD, MISES, SHARE, PipePage, are_same, find_pipe
from page import serve
from PIL import Image
from playwright.sync_api import sync_playwright
from server import Proxy, cpu, direct_bytes, memory
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

if TYPE_CHECKING:
    from collections.abc import Callable

    from acceptance import Pixels
    from playwright.sync_api import Browser, FloatRect

USERS = 10
TOOLS_PORT = 9333
#: the steps asked one after another, for the time of a step: each one new to the page, then steps
#: that it has shown, which a browser may have kept
NEW = (0, 6, 12, 18, 10, 4, 16, 2, 8, 14)
AGAIN = (0, 10, 4, 16, 6)
#: seconds without a new image after which the last one is the final one
CALM = 1.0
#: the difference of a pixel between two sizes, and the least number of such pixels
FACET = (6, 60)
#: the moves of the mouse per second and the seconds of the drag, and the single moves
RATE, DRAG, MOVES = 60, 3.0, 8
#: the drags to count the images drawn: without a graphics card, the speed of one drag varies a lot
DRAGS = 3
#: the mean difference of the pixels above which two images are not the same
NEAR = 4.0
#: a corner of the page, out of the view
AWAY = (2, 2)
#: seconds during which ten pages work
WORK = 20.0
#: how to get a graphics card in headless Chromium, on Linux
GPU = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl-egl"]
RENDERER = """() => {
    const gl = document.createElement('canvas').getContext('webgl');
    const names = gl?.getExtension('WEBGL_debug_renderer_info');
    return names ? gl.getParameter(names.UNMASKED_RENDERER_WEBGL) : 'none';
}"""


class Tools:
    """A connection to the page's developer tools, which waits for no answer.

    Playwright waits for the page after each move of the mouse: it makes 35 of them a second.
    """

    def __init__(self, app: PipePage) -> None:
        session = app.page.context.new_cdp_session(app.page)
        target = session.send("Target.getTargetInfo")["targetInfo"]["targetId"]
        session.detach()
        self.frames: list[tuple[float, str]] = []
        self._socket = connect(f"ws://127.0.0.1:{TOOLS_PORT}/devtools/page/{target}", max_size=None)
        self._number = itertools.count(1)
        threading.Thread(target=self._listen, daemon=True).start()

    def send(self, method: str, **parameters: Any) -> None:
        message = {"id": next(self._number), "method": method, "params": parameters}
        self._socket.send(json.dumps(message))

    def _listen(self) -> None:
        with contextlib.suppress(ConnectionClosed):
            for text in self._socket:
                message = json.loads(text)
                if message.get("method") == "Page.screencastFrame":
                    frame = message["params"]
                    self.frames.append((frame["metadata"]["timestamp"], frame["data"]))
                    self.send("Page.screencastFrameAck", sessionId=frame["sessionId"])

    def move(self, x: float, y: float) -> None:
        """Move the mouse with its left button down."""
        kind = {"type": "mouseMoved", "button": "left", "buttons": 1}
        self.send("Input.dispatchMouseEvent", x=x, y=y, **kind)

    def close(self) -> None:
        self._socket.close()


class Film:
    """The frames that the page draws, with their times."""

    def __init__(self, app: PipePage) -> None:
        self.app, self.tools = app, Tools(app)
        self.frames = self.tools.frames
        self._box: FloatRect | None = None
        self.tools.send("Page.startScreencast", format="jpeg", quality=90)

    def stop(self) -> None:
        self.tools.close()

    def _cut(self, data: str) -> Pixels:
        """Get the 3D view in a frame."""
        box = self._box = self._box or self.app.view()
        left, top = round(box["x"]), round(box["y"])
        area = (left, top, left + round(box["width"]), top + round(box["height"]))
        frame = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB").crop(area)
        return np.asarray(frame).astype(np.int16)

    def last(self) -> Pixels | None:
        return self._cut(self.frames[-1][1]) if self.frames else None

    def images(self, start: float, *, closely: bool = False) -> list[tuple[float, Pixels]]:
        """Get the images of the view since `start`, each once, with the seconds since then.

        `closely` sees the facets of another size, which hardly change the image.
        """

        def differs(one: Pixels, other: Pixels) -> bool:
            if closely:
                return int((np.abs(one - other).max(axis=2) > FACET[0]).sum()) > FACET[1]
            return not _is_near(one, other) or not are_same(one, other)

        found: list[tuple[float, Pixels]] = []
        for moment, data in list(self.frames):
            image = self._cut(data)
            is_new = not found or not np.array_equal(image, found[-1][1])
            if is_new and (not found or differs(image, found[-1][1])):
                found.append((moment - start, image))
        return found


def film(
    app: PipePage,
    act: Callable[[], float | None],
    wait: Callable[[], None],
    *,
    closely: bool = False,
    finals: list[Pixels] | None = None,
) -> dict[str, float]:
    """Do `act`, and give the milliseconds to the first new image and to the final one.

    The time starts with `act`, or at the time that it gives. `finals` receives the final image.
    """
    camera = Film(app)
    app.pause(0.3)  # the screencast begins with the image before
    start = time.time()
    start = act() or start
    wait()
    _calm_down(app, camera)
    camera.stop()
    images = camera.images(start, closely=closely)
    late = [moment for moment, _ in images if moment > 0]
    if not late:
        return {}
    if finals is not None:
        finals.append(images[-1][1])
    return {"first_ms": late[0] * 1000, "final_ms": late[-1] * 1000, "images": len(late)}


def _calm_down(app: PipePage, camera: Film) -> None:
    """Wait until the view stays the same for `CALM` seconds, for 30 seconds at most.

    The rest of the page can go on: the cursor blinks in a field.
    """
    begin = since = time.monotonic()
    before = camera.last()
    while time.monotonic() - since < CALM and time.monotonic() - begin < 30:  # noqa: PLR2004 (there)
        app.pause(0.2)
        now = camera.last()
        if before is None or now is None or not np.array_equal(before, now):
            before, since = now, time.monotonic()


def open_page(browser: Browser, url: str) -> PipePage:
    context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")
    return PipePage(context, url)


def time_opening(browser: Browser, url: str) -> tuple[PipePage, float]:
    """Open a page, and give the milliseconds to the pipe: the first image that shows it whole."""
    context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")
    app = PipePage(context, "about:blank")
    camera = Film(app)
    start = time.time()
    # with ten pages that draw without a graphics card, the last ones open slowly
    app.page.goto(url, timeout=LOAD * 1000)
    app.wait_for_state("Small", MISES, 20, timeout=LOAD)
    _calm_down(app, camera)
    camera.stop()
    images = camera.images(start)
    final = images[-1][1]
    shown = [moment for moment, image in images if find_pipe(image).mean() > SHARE]
    whole = [moment for moment, image in images if are_same(image, final)]
    return app, min(moment for moment in whole if moment in shown) * 1000


def time_steps(
    app: PipePage,
    size: str,
    steps: tuple[int, ...],
    exchanged: Callable[[], int],
    looks: dict[int, Pixels] | None = None,
) -> dict[str, float]:
    """Time each step of `steps`. `looks` receives the final image of each one."""
    times, control, before = [], app.field("Step"), exchanged()
    app.page.mouse.move(*AWAY)  # over the view, it would ask some apps for a value at each step
    for step in steps:
        finals: list[Pixels] = []
        done = film(
            app,
            lambda step=step: app.fill("Step", step, 0, control),  # type: ignore[misc]
            lambda step=step: app.wait_for_state(size, MISES, step),  # type: ignore[misc]
            finals=finals,
        )
        if done:
            times.append(done)
            if looks is not None:
                looks[step] = finals[0]
    return {
        "first_ms": statistics.median(one["first_ms"] for one in times),
        "final_ms": statistics.median(one["final_ms"] for one in times),
        "seen": len(times),
        "bytes": (exchanged() - before) / len(steps),
    }


def _is_near(one: Pixels, other: Pixels) -> bool:
    """Tell, from a few pixels, whether two images can be the same: `are_same` takes longer."""
    few = slice(None, None, 8)
    return float(np.abs(one[few, few] - other[few, few]).mean()) < NEAR


def count_fast(app: PipePage, size: str, looks: dict[int, Pixels]) -> dict[str, Any]:
    """Count the steps whose image shows while "Step" goes from 0 to 20 in two seconds.

    An app can show other images between two steps: a pipe without its colors, or a faded one. So
    each image is compared with those of the steps: `looks`, and the missing ones, asked afterwards.
    """
    app.set_step(0, size)
    app.settle()
    control, camera = app.field("Step"), Film(app)
    app.pause(0.3)
    start, begin = time.time(), time.monotonic()
    for step in range(1, 21):
        app.fill("Step", step, 0, control)
        app.pause(max(begin + step / 10 - time.monotonic(), 0))
    app.wait_for_state(size, MISES, 20)
    _calm_down(app, camera)
    camera.stop()
    images = camera.images(start)[1:]
    # from the same film as `images`: a screenshot has other pixels
    time_steps(app, size, tuple(sorted(set(range(1, 21)) - set(looks))), lambda: 0, looks)
    shown = [
        step
        for step in range(1, 21)
        if any(_is_near(image, looks[step]) and are_same(image, looks[step]) for _, image in images)
    ]
    return {
        "steps": len(shown),
        "shown": shown,
        "images": len(images),
        "last_s": images[-1][0] if images else 0.0,
    }


def _drag(tools: Tools, x: float, y: float) -> None:
    begin = time.time()
    for move in range(int(RATE * DRAG)):
        angle = move / RATE * 2
        tools.move(x + 150 * np.sin(angle), y + 60 * np.sin(2 * angle))
        time.sleep(max(begin + (move + 1) / RATE - time.time(), 0))


def _count_drawn(app: PipePage, x: float, y: float) -> float:
    """Get the images per second that Chromium draws while the mouse drags, without a screencast.

    The screencast copies each image from the graphics card, which holds the page at 35 or so. This
    count has no such limit, but an image that is drawn again counts too: `turn` gives both.
    """
    browser, tools = app.page.context.browser, Tools(app)
    assert browser is not None
    browser.start_tracing(page=app.page, categories=["disabled-by-default-devtools.timeline.frame"])
    start = time.time()
    _drag(tools, x, y)
    seconds = time.time() - start
    events = json.loads(browser.stop_tracing())["traceEvents"]
    tools.close()
    return sum(event["name"] == "DrawFrame" for event in events) / seconds


def turn(app: PipePage) -> dict[str, float]:
    """Drag the pipe for `DRAG` seconds, then move the mouse a few times alone."""
    box = app.view()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    mouse, camera = app.page.mouse, Film(app)
    mouse.move(x, y)
    app.pause(0.3)
    start = time.time()
    mouse.down()
    _drag(camera.tools, x, y)
    end = time.time() - start
    app.pause(1.5)
    images = [moment for moment, _ in camera.images(start) if 0 < moment <= end]
    camera.stop()
    drawn = [_count_drawn(app, x, y) for _ in range(DRAGS)]
    single = []
    for move in range(MOVES):
        app.pause(0.5)
        camera = Film(app)
        app.pause(0.3)
        start = time.time()
        camera.tools.move(x + (40 if move % 2 else -40), y + 5 * move)
        app.pause(1.2)
        camera.stop()
        single += [moment for moment, _ in camera.images(start) if moment > 0][:1]
    mouse.up()
    return {
        "images_per_s": len(images) / end,
        "drawn_per_s": statistics.median(drawn),
        "slowest_drag": min(drawn),
        "fastest_drag": max(drawn),
        "moves_per_s": RATE * DRAG / end,
        "move_ms": statistics.median(single) * 1000 if single else float("nan"),
    }


def work(apps: list[PipePage], size: str, root: int) -> dict[str, float]:
    """Turn the pipe and change the step in every page, in turn, and watch the server."""
    begin, busy, most, rounds = time.monotonic(), cpu(root), 0.0, 0
    while time.monotonic() - begin < WORK:
        for app in apps:
            app.fill("Step", 3 + 7 * (rounds % 3), pause=0)
            app.drag(60, 20)
            app.page.mouse.move(*AWAY)
        rounds += 1
        most = max(most, memory(root))
    for app in apps:
        app.wait_for_state(size, MISES, 3 + 7 * ((rounds - 1) % 3), timeout=LOAD)
    changes = rounds * len(apps)
    return {"peak_mib": most, "cpu_ms_per_change": (cpu(root) - busy) * 1000 / changes}


class Clock:
    """Tell how long each part of the measure takes, on the error output."""

    def __init__(self, name: str) -> None:
        self.name, self._last = name, time.monotonic()

    def tell(self, part: str) -> None:
        now = time.monotonic()
        print(f"  {self.name}, {part}: {now - self._last:.0f} s", file=sys.stderr, flush=True)  # noqa: T201 (a script)
        self._last = now


def get_browser_memory(browser: Browser) -> float:
    """Get the memory of all the processes of Chromium, in MiB."""
    session = browser.new_browser_cdp_session()
    processes = session.send("SystemInfo.getProcessInfo")["processInfo"]
    session.detach()
    return memory(next(one["id"] for one in processes if one["type"] == "browser"))


def measure_page(folder: Path, size: str, browser: Browser, output: Path) -> dict[str, Any]:
    """Measure what one user sees, and the bytes."""
    result: dict[str, Any] = {"load": os.getloadavg()[0]}
    blank = get_browser_memory(browser)
    clock, begin = Clock(f"{folder.name} {size}"), time.perf_counter()
    with serve(folder, output) as server:
        result["server_start_s"] = time.perf_counter() - begin
        port = int(server.url.rpartition(":")[2])
        proxy = Proxy(port)

        def exchanged() -> int:
            return proxy.count + direct_bytes(server.pid, port)

        app, result["open_first_ms"] = time_opening(browser, f"http://localhost:{proxy.port}")
        result["open_bytes"] = exchanged()
        other, result["open_again_ms"] = time_opening(browser, server.url)
        other.page.context.close()
        clock.tell("open")
        for time_of in ("size_first", "size_again") if size != "Small" else ():
            if time_of == "size_again":
                app.choose("Size", "Small")
                app.wait_for_state("Small", MISES, 20, timeout=LOAD)
            app.settle()
            before = exchanged()
            done = film(
                app,
                lambda: app.choose("Size", size, pause=0),
                lambda: app.wait_for_state(size, MISES, 20, timeout=LOAD),
                closely=True,
            )
            result[f"{time_of}_ms"] = done.get("final_ms")
            result[f"{time_of}_bytes"] = exchanged() - before
        clock.tell("size")
        app.settle()
        looks: dict[int, Pixels] = {}
        result["step"] = time_steps(app, size, NEW, exchanged, looks)
        result["step_again"] = time_steps(app, size, AGAIN, exchanged)
        clock.tell("step")
        before = exchanged()
        result["turn"] = turn(app)
        result["turn_bytes"] = exchanged() - before
        result["page_mib"] = get_browser_memory(browser) - blank
        clock.tell("turn")
        if app.look_for_field("Deformation"):
            app.fill("Deformation", 100)
            app.settle()
            result["deformed_step"] = time_steps(app, size, NEW, exchanged)
            clock.tell("deformed step")
        app.page.context.close()
        # a new page, which has shown none of these steps
        app = open_page(browser, server.url)
        app.wait_for_state("Small", MISES, 20, timeout=LOAD)
        if size != "Small":
            app.choose("Size", size)
            app.wait_for_state(size, MISES, 20, timeout=LOAD)
        result["fast"] = count_fast(app, size, looks)
        clock.tell("fast")
        app.page.context.close()
    return result


def measure_server(folder: Path, size: str, browser: Browser, output: Path) -> dict[str, Any]:
    """Measure the server's memory and CPU time, for one user then for ten."""
    result: dict[str, Any] = {"load": os.getloadavg()[0]}
    clock = Clock(f"{folder.name} {size}")
    with serve(folder, output) as server:
        apps: list[PipePage] = []
        for users in (1, USERS):
            while len(apps) < users:
                apps.append(open_page(browser, server.url))
                apps[-1].wait_for_state("Small", MISES, 20, timeout=LOAD)
                if size != "Small":
                    apps[-1].choose("Size", size)
                    apps[-1].wait_for_state(size, MISES, 20, timeout=LOAD)
            result[f"pages_{users}_mib"] = memory(server.pid)
            clock.tell(f"open {users}")
            result[f"work_{users}"] = work(apps, size, server.pid)
            clock.tell(f"work {users}")
        for one in apps:
            one.page.context.close()
        time.sleep(60)
        result["closed_mib"] = memory(server.pid)
    return result


PARTS = {"page": measure_page, "server": measure_server}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--apps", type=Path, nargs="+", required=True, help="Folders with run.sh.")
    parser.add_argument("--sizes", nargs="+", default=["Small", "Medium", "Large"])
    parser.add_argument("--only", nargs="+", choices=PARTS, default=list(PARTS))
    parser.add_argument("--gpu", action="store_true", help="Give Chromium the graphics card.")
    parser.add_argument("--output", type=Path, default=Path("results.json"))
    arguments = parser.parse_args()
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    logs = arguments.output.resolve().with_suffix("")
    logs.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[f"--remote-debugging-port={TOOLS_PORT}", *(GPU if arguments.gpu else [])],
            channel="chromium" if arguments.gpu else None,
        )
        page = browser.new_page()
        results["renderer"] = page.evaluate(RENDERER)
        page.close()
        for folder in arguments.apps:
            for size in arguments.sizes:
                for part in arguments.only:
                    name = f"{folder.name} {size} {part}"
                    results[name] = PARTS[part](folder.resolve(), size, browser, logs)
                    arguments.output.write_text(json.dumps(results, indent=2) + "\n")
                    print(name, json.dumps(results[name]), flush=True)  # noqa: T201 (a script)
        browser.close()


if __name__ == "__main__":
    main()
