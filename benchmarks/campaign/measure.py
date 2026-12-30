# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow", "playwright==1.60.0", "scipy", "websockets"]
# ///
r"""Measure the explorers, all in the same way, on the images that headless Chromium draws.

Run each app's `setup.sh` first. `SPEC.md` ("What is compared") says what each number is. The parts:

- **prepare:** the picture of each value of the drag, and where the marks are. The other parts need
  it: run it once for each app and size;
- **page:** the gestures of one page, on one network;
- **load:** the same for one more page beside 1, 10, or 50 that work (`work.py`), and the server;
- **floor:** what the script reads on a small page that only draws.

Each part starts a new server and a new browser, and adds a line to the results:

    uv run measure.py prepare --app apps/react --size "5,000 runs" --output results
    uv run measure.py page --app apps/react --size "5,000 runs" --network Far --output results
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import numpy as np
from acceptance import (
    ALONE,
    CURRENT,
    FILTERS,
    HEADERS,
    HEIGHTS,
    KEPT,
    LARGE,
    LOAD,
    MASS,
    MIDDLE,
    POINTED,
    POINTS,
    POWERS,
    PRESSURE,
    SMALL,
    TEAM,
    VALUE,
    WARM_UP,
    Explorer,
    M,
    Scale,
    T,
    check_marks,
    find_alone,
    select,
)
from campaign import Campaign, load
from film import Film, Tools, film, find_shown, has_changed
from page import CheckError, Report, Server, expect, serve, wait_until
from playwright.sync_api import Error, sync_playwright
from relay import NETWORKS, Relay
from server import cpu, memory

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import Self

    from acceptance import Limits
    from film import Box, Pixels, Point
    from playwright.sync_api import Browser

#: what a gesture can raise when the page does not follow
FAILURES = (CheckError, Error, OSError, ValueError, IndexError, TypeError)
TOTAL = {SMALL: 5000, LARGE: 50_000}
#: the charts that a filter changes
CHARTS = [MASS, PRESSURE, HEIGHTS, POWERS]
#: the drag: its first and last value, its seconds, and its moves per second
FROM, TO, SECONDS, RATE = 180, 40, 3.0, 60
#: the values where `prepare` looks for the place of the hand
HELD = (50, 150)
#: the milliseconds that the script can be late in a drag: with more, something held the machine
LATE = 50
#: how often each gesture is done
TIMES = {
    "open": 3,
    "campaign": 2,
    "drag": 2,
    "release": 6,
    "selection": 4,
    "gesture": 8,
    "far": 4,
    "burst": 3,
}
#: how often in a page beside others
FEWER = {"drag": 2, "release": 3, "gesture": 4, "far": 2}
#: the runs of this page and those of the others, when others work: no one sees both
OWN: dict[str, tuple[float, float]] = {"Fins": (4.0, 16.0)}
#: the most pages that one process of `work.py` holds
TOGETHER = 10
#: a corner of the page, out of the charts
AWAY = (2.0, 2.0)
#: the inside of a chart of points that is taken to find marks without another one near them: the
#: smallest that an app can have, for the same runs in each app
INSIDE, APART = (340, 180), 16
#: half of the box around a mark
REACH = 14
USERS = (1, 10, 50)
#: no page can reach another machine
ARGUMENTS = ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"]
#: how to get a graphics card in headless Chromium, on Linux
GPU = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl-egl"]
RENDERER = """() => {
    const gl = document.createElement('canvas').getContext('webgl');
    const names = gl?.getExtension('WEBGL_debug_renderer_info');
    return names ? gl.getParameter(names.UNMASKED_RENDERER_WEBGL) : 'none';
}"""
#: what scrolls the rows of a table: the table, a box in it, or one around it
SCROLLER = """table => {
    const boxes = [table, ...table.querySelectorAll('*')];
    for (let box = table.parentElement; box; box = box.parentElement) boxes.push(box);
    const scrolls = box => /auto|scroll/.test(getComputedStyle(box).overflowY)
        && box.scrollHeight > box.clientHeight + 40;
    return boxes.find(scrolls);
}"""
SCROLL = "(box, share) => { box.scrollTop = share * (box.scrollHeight - box.clientHeight); }"


class SlowExplorer(Explorer):
    """An explorer that `film.Tools` slows."""

    #: how many times slower the processor of the page is, 0 for its whole speed
    slow = 0


class Subject:
    """A page of the app that is measured, on its network, and its gestures."""

    def __init__(  # noqa: PLR0913 (what a page needs)
        self, app: Explorer, relay: Relay, port: int, size: str, known: Known, *, calm: float
    ) -> None:
        self.app, self.relay, self.port, self.size, self.known = app, relay, port, size, known
        self.calm = calm
        #: the filters that stay after a reset
        self.base: Limits = {}
        self.campaign: Campaign = load(size)
        app.scales = known.scales
        self.boxes = {title: self.box(title) for title in (*CHARTS, WARM_UP)}
        self.boxes["Runs"] = box_of(app.table())

    def box(self, title: str) -> Box:
        return box_of(self.app.chart(title))

    def time(
        self,
        names: list[str],
        act: Callable[[Tools], float | None],
        wait: Callable[[], object],
        boxes: list[Box] | None = None,
        is_done: Callable[[list[tuple[float, list[Pixels]]]], bool] | None = None,
    ) -> list[float | None]:
        """Do `act`, and give the milliseconds to the final picture of each chart, or box."""
        boxes = boxes or [self.boxes[name] for name in names]
        return film(self.app, self.port, boxes, act, wait, self.calm, is_done)

    def shows(self, pictures: list[tuple[float, list[Pixels]]], value: int) -> bool:
        """Tell whether the four charts end with the runs up to `value`: see `prepare`."""
        known = self.known.pictures(self.size, self.base)
        wanted = [(0.0, [one[FROM - value] for one in known])]
        last = [(0.0, pictures[-1][1][: len(CHARTS)])]
        return bool((find_shown(last, known) == find_shown(wanted, known)).all())

    @property
    def runs(self) -> list[int]:
        """The runs that the page shows without other filters."""
        return select(self.campaign, self.base)

    def wait_for_count(self, count: int) -> None:
        self.app.wait_for_count(count, TOTAL[self.size], LOAD)

    def wait_for_runs(self, limits: Limits) -> None:
        self.wait_for_count(len(select(self.campaign, {**self.base, **limits})))

    def settle(self) -> None:
        """Wait until the page is still.

        Beside pages that work, the text that counts the decisions of the campaign can change all
        the time: wait only for what the gestures use, which shows none of the others' runs.
        """
        boxes = [(0, 0, 1440, 900)]
        if self.base == OWN:
            boxes = [*self.boxes.values(), self.slider_box()]
        with Film(self.app, self.port) as camera:
            is_calm = camera.wait_for_calm(boxes, self.calm)
        expect(is_calm, "the page does not stop changing")

    def slider_box(self) -> Box:
        """Get the box around the two handles of the filter that is dragged."""
        (x0, y), (x1, _) = self.ends(T)
        return round(x0) - REACH, round(y) - REACH, round(x1) + REACH, round(y) + REACH

    def reset(self) -> None:
        self.app.click("Reset filters")
        self.app.set_filters(self.base)
        self.app.leave_charts()
        self.wait_for_runs({})
        self.settle()
        if self.known.has_pictures(self.size, self.base):
            boxes = [self.boxes[title] for title in CHARTS]
            with Film(self.app, self.port) as camera:
                final = camera.wait_for_final(
                    boxes, self.calm / 3, lambda seen: self.shows(seen, FROM)
                )
            expect(final, "the charts do not come back after a reset")

    # the filters

    def ends(self, name: str) -> tuple[Point, Point]:
        """Get the middle of the two handles of a filter, which are at its limits."""
        lowest, highest = (handle.evaluate(MIDDLE) for handle in self.app.handles(name))
        return (lowest[0], lowest[1]), (highest[0], highest[1])

    def drag_highest(self, tools: Tools, name: str, value: float) -> float:
        """Bring the highest handle from its limit to about `value` in a sixth of a second."""
        (x0, _), (x1, y) = self.ends(name)
        first, last, _ = FILTERS[name]
        x = x0 + (x1 - x0) * (value - first) / (last - first)
        tools.move((x1, y))
        tools.press((x1, y))
        for move in range(1, 11):
            tools.move((x1 + (x - x1) * move / 10, y), held=True)
            time.sleep(1 / RATE)
        start = time.time()
        tools.release((x, y))
        return start

    def find_hand(self) -> tuple[float, float]:
        """Find the places of the hand between two values, as a share of the way of the handle.

        A slider can keep its handles inside its line: the value is then not where the handle is.
        """
        self.reset()
        (x0, _), (x1, y) = self.ends(T)
        tools = self.tools()
        tools.move((x1, y))
        tools.press((x1, y))
        edges = []
        for value in HELD:
            guess = (value - FILTERS[T][0]) / (FILTERS[T][1] - FILTERS[T][0])
            low, high = guess - 0.08, guess + 0.08
            for _ in range(9):
                share = (low + high) / 2
                tools.move((x0 + (x1 - x0) * share, y), held=True)
                self.app.pause(0.25)
                if float(self.app.handles(T)[1].evaluate(VALUE)) <= value:
                    low = share
                else:
                    high = share
            edges.append(low)
        tools.release((x1, y))
        self.app.pause(0.3)
        tools.close()
        return edges[0], edges[1]

    def narrow(self, limits: Limits) -> None:
        """Set filters, with the mouse, then with the keyboard: a key per step is slow on Far."""
        self.app.click("Reset filters")
        self.wait_for_count(TOTAL[self.size])
        self.settle()
        for name, (low, high) in limits.items():
            first, last, _ = FILTERS[name]
            if high != last:
                tools = self.tools()
                self.drag_highest(tools, name, high)
                self.app.pause(0.3)
                tools.close()
                self.app.filter(name, high=high)
            if low != first:
                self.app.filter(name, low=low)
        self.app.leave_charts()
        self.wait_for_count(len(select(self.campaign, limits)))

    def measure_drag(self) -> dict[str, Any]:
        """Drag the handle slowly: the delay of each chart behind the hand, and its changes."""
        self.reset()
        (x0, _), (x1, y) = self.ends(T)
        one, two = self.known.hand

        def find_x(value: float) -> float:
            share = one + (value - HELD[0] - 0.5) * (two - one) / (HELD[1] - HELD[0])
            return x0 + (x1 - x0) * share

        x2 = find_x(TO)
        boxes = [self.boxes[title] for title in CHARTS]
        with Film(self.app, self.port) as camera:
            tools = camera.tools
            tools.move((x1, y))
            tools.press((x1, y))
            self.app.pause(0.3)
            begin, moves = time.time(), int(SECONDS * RATE)
            #: when the hand was at each place: a busy machine can hold it back
            sent = [0.0]
            for move in range(1, moves + 1):
                time.sleep(max(begin + move / RATE - time.time(), 0))
                tools.move((x1 + (x2 - x1) * move / moves, y), held=True)
                sent.append(time.time() - begin)
            took = sent[-1]
            tools.release((x2, y))
            self.app.pause(0.5)
            final = camera.wait_for_final(boxes, self.calm, lambda seen: self.shows(seen, TO))
            pictures = final or camera.pictures(boxes)
        ended = float(self.app.handles(T)[1].evaluate(VALUE))
        shown = FROM - find_shown(pictures, self.known.pictures(self.size, self.base))
        moments = np.array([moment for moment, _ in pictures]) - begin
        during = (moments > 0) & (moments <= took)
        # a slider goes to a value when the hand is halfway from the one before
        order = np.arange(moves + 1)
        hands = {
            value: float(np.interp((x1 - find_x(value + 0.5)) / (x1 - x2) * moves, order, sent))
            for value in range(FROM - 1, TO - 1, -1)
        }
        # all the charts are at a value once the last one is, and for more than a frame
        late = shown.max(axis=1)
        late = np.maximum(late, np.append(late[1:], late[-1]))
        changes = {
            title: int((np.diff(shown[:, index])[during[1:]] != 0).sum()) / took
            for index, title in enumerate(CHARTS)
        }
        return {
            "delays_ms": find_delays(moments, late, hands),
            "changes_per_s": min(changes[MASS], changes[PRESSURE]),
            "changes": changes,
            "frames": int(during.sum()),
            "ended": ended,
            #: false when the charts never show the end of the drag
            "final": final is not None,
            #: the most that this script itself was late
            "hand_late_ms": float(np.max(np.array(sent) - order / RATE) * 1000),
        }

    def measure_drags(self, times: int) -> dict[str, list[Any]]:
        """Drag `times` times. One that the machine disturbed is done again, and kept apart."""
        found: dict[str, list[Any]] = {"drag": [], "drag_disturbed": []}
        while len(found["drag"]) < times and len(found["drag_disturbed"]) < 2 * times:
            one = self.measure_drag()
            found["drag" if one["hand_late_ms"] < LATE else "drag_disturbed"].append(one)
        found["drag_missing"] = [times - len(found["drag"])]
        return found

    def measure_releases(self, times: int) -> list[float | None]:
        """Drag a handle quickly, and time the final charts and table from its release."""
        found = []
        for value in (60, 90, 45, 120, 75, 50)[:times]:
            self.reset()

            def read_high() -> float:
                return float(self.app.handles(T)[1].evaluate(VALUE))

            done = self.time(
                [*CHARTS, "Runs"],
                lambda tools, value=value: self.drag_highest(tools, T, value),
                lambda: self.wait_for_runs({T: (25.0, read_high())}),
                is_done=lambda pictures: self.shows(pictures, round(read_high())),
            )
            found.append(find_last(done))
        return found

    # the charts of points

    def on_page(self, title: str, place: Point) -> Point:
        box = self.app.chart(title).bounding_box()
        assert box is not None
        return box["x"] + place[0], box["y"] + place[1]

    def measure_selections(self, times: int) -> list[float | None]:
        """Draw a rectangle, and time the charts and the table from the release of the button."""
        self.reset()
        found = []
        for start, end in find_rectangles(self.app.scales[MASS], self.campaign)[:times]:

            def act(tools: Tools, start: Point = start, end: Point = end) -> float:
                (x0, y0), (x1, y1) = self.on_page(MASS, start), self.on_page(MASS, end)
                tools.move((x0, y0))
                tools.press((x0, y0))
                for move in range(1, 16):
                    share = move / 15
                    tools.move((x0 + (x1 - x0) * share, y0 + (y1 - y0) * share), held=True)
                    time.sleep(1 / RATE)
                released = time.time()
                tools.release((x1, y1))
                return released

            def wait() -> None:
                wait_until(lambda: self.app.count() < len(self.runs), lambda: "no selection", LOAD)

            # the table can start with the same runs: it need not change
            done = self.time(
                [*CHARTS, "Runs"],
                act,
                wait,
                is_done=lambda pictures: has_changed(pictures, len(CHARTS)),
            )
            found.append(find_last(done))
            middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
            self.app.page.mouse.click(*self.on_page(MASS, middle))
            self.app.leave_charts()
            self.wait_for_runs({})
            self.settle()
        return found

    def measure_pointing(self, times: int) -> dict[str, list[float | None]]:
        """Point at runs that were not shown yet: their mark in the other chart, and their curve."""
        limits, targets = find_pointing(self.campaign)
        self.narrow(limits)
        self.settle()
        marks: list[float | None] = []
        curves: list[float | None] = []
        for here, run in [*targets[::2], *targets[1::2]][:times]:
            there = PRESSURE if here == MASS else MASS
            x, y = self.on_page(there, self.app.scales[there].place(self.campaign, there, run))
            around = (round(x) - REACH, round(y) - REACH, round(x) + REACH, round(y) + REACH)
            place = self.on_page(here, self.app.scales[here].place(self.campaign, here, run))
            mark, curve = self.time(
                [],
                lambda tools, place=place: tools.move(place),
                lambda run=run: self.app.wait_for_text(POINTED, f"Pointed: run {run}", LOAD),
                [around, self.boxes[WARM_UP]],
            )
            marks.append(mark)
            curves.append(curve)
            self.app.leave_charts()
            self.app.wait_for_text(POINTED, "Pointed: none", LOAD)
            self.settle()
        return {"mark_ms": marks, "curve_ms": curves}

    # the table

    def middle(self, place: Any) -> Point:
        box = place.bounding_box()
        return box["x"] + min(box["width"] / 2, 40), box["y"] + box["height"] / 2

    def measure_sorts(self, times: int) -> list[float | None]:
        self.reset()
        found = []
        columns = [M, "Pressure drop (Pa)", "Cost (€)", T, "Power (W)", "Fin height (mm)"]
        for name in columns[:times]:
            header = self.app.table().get_by_role("columnheader", name=name).first
            place, at = self.middle(header), HEADERS.index(name)
            values = self.campaign.columns[name][np.array(self.runs) - 1]
            lowest = float(np.nanmin(values))

            def is_sorted(at: int = at, lowest: float = lowest) -> bool:
                rows = self.app.rows()
                return bool(rows and rows[0][at]) and abs(float(rows[0][at]) - lowest) < 0.06  # noqa: PLR2004 (a decimal)

            try:
                found += self.time(
                    ["Runs"],
                    lambda tools, place=place: tools.click(place),
                    lambda is_sorted=is_sorted, name=name: wait_until(
                        is_sorted, lambda: f'the table is not sorted by "{name}"', LOAD
                    ),
                )
            except CheckError:
                found.append(None)
        header = self.app.table().get_by_role("columnheader", name="Run").first
        header.click()
        self.app.leave_charts()
        first = str(self.runs[0])
        wait_until(
            # a busy page can draw its rows again: it shows none for a moment
            lambda: (rows := self.app.rows()) and rows[0][0] == first,
            lambda: "not sorted by run",
            LOAD,
        )
        return found

    def measure_scrolls(self, times: int) -> list[float | None]:
        """Go from the top of the table to its middle, or near it."""
        found = []
        runs = self.runs
        places = {str(run): place for place, run in enumerate(runs)}
        # found before: to look for it takes time in a page of many elements
        box = self.app.table().evaluate_handle(SCROLLER).as_element()
        expect(box, "no box scrolls the table")
        assert box is not None
        for share in (0.5, 0.4, 0.6, 0.55)[:times]:
            box.evaluate(SCROLL, 0)
            wait_until(
                lambda: (rows := self.app.rows()) and rows[0][0] == str(runs[0]),
                lambda: "not at the top",
                LOAD,
            )
            self.settle()

            def act(_: Tools, share: float = share) -> None:
                box.evaluate(SCROLL, share)

            def is_there(share: float = share) -> bool:
                rows = self.app.rows()
                return bool(rows) and (
                    abs(places.get(rows[0][0], -1e9) - share * len(runs)) < len(runs) / 50
                )

            found += self.time(
                ["Runs"],
                act,
                lambda is_there=is_there: wait_until(is_there, lambda: "no rows there", LOAD),
            )
        box.evaluate(SCROLL, 0)
        self.settle()
        return found

    def decision(self, run: int) -> str:
        rows = {row[0]: row[-1] for row in self.app.rows()}
        shown = rows.get(str(run), "?")
        return shown if shown in {"Kept", "Rejected", "?"} else ""

    def wait_for_decision(self, run: int, wanted: str) -> None:
        wait_until(
            lambda: self.decision(run) == wanted,
            lambda: f'the run {run} is "{self.decision(run)}", and not "{wanted}"',
            LOAD,
        )

    def go_to(self, run: int) -> None:
        """Click a row at the top of the table."""
        self.app.click_row(run)
        self.app.leave_charts()
        self.settle()

    def next_runs(self, run: int, count: int, least: int) -> list[int]:
        """Get the runs of the next rows: those shown, in their order, `count` at most."""
        shown = [int(row[0]) for row in self.app.rows()]
        after = shown[shown.index(run) + 1 :]
        expect(len(after) >= least, f"the table shows {len(after)} rows below the run {run}")
        return after[:count]

    def key(self, name: str, wait: Callable[[], object], *, ctrl: bool = False) -> float | None:
        return self.time(["Runs"], lambda tools: tools.key(name, ctrl=ctrl), wait)[0]

    def measure_keys(self, times: int, runs: list[int]) -> dict[str, list[float | None]]:
        """Press ↓ then K on the rows of `runs`, after the first, and undo it all."""
        found: dict[str, list[float | None]] = {"down_ms": [], "keep_ms": [], "undo_ms": []}
        self.go_to(runs[0])
        for run in runs[1 : times + 1]:

            def is_current(run: int = run) -> None:
                self.app.wait_for_text(CURRENT, f"Current: run {run}", LOAD)

            found["down_ms"].append(self.key("ArrowDown", is_current))
            found["keep_ms"].append(
                self.key("k", lambda run=run: self.wait_for_decision(run, "Kept"))
            )
        for run in reversed(runs[1 : times + 1]):
            found["undo_ms"].append(
                self.key("z", lambda run=run: self.wait_for_decision(run, ""), ctrl=True)
            )
        return found

    def measure_bursts(
        self, times: int, runs: list[int], other: Explorer
    ) -> dict[str, list[float | None]]:
        """Press ↓ K ten times in a second: the time from the last key, and the wrong decisions."""
        late: list[float | None] = []
        wrong: list[float | None] = []
        for _ in range(times):
            self.go_to(runs[0])

            def act(tools: Tools) -> float:
                begin = time.time()
                for number in range(20):
                    time.sleep(max(begin + number * 0.05 - time.time(), 0))
                    start = time.time()
                    tools.key("k" if number % 2 else "ArrowDown")
                return start

            arrived = [False]

            def wait(arrived: list[bool] = arrived) -> None:
                with contextlib.suppress(CheckError):  # the wrong ones are counted below
                    self.app.wait_for_decisions(10, 0, TEAM)
                    arrived[0] = True

            done = self.time(["Runs"], act, wait)
            late += done if arrived[0] else [None]
            with contextlib.suppress(CheckError):  # it is a colleague's page: it can be later
                other.wait_for_decisions(10, 0, TEAM)
            wanted = {str(run): "Kept" for run in runs[1:11]}
            for page in (self.app, other):
                shown: dict[str, str] = {}
                for up in (100_000, -150, -150):  # from the top, a few rows further
                    page.scroll_table(up)
                    page.pause(self.calm)
                    shown |= {row[0]: row[-1] for row in page.rows()}
                wrong.append(sum(shown.get(run) != one for run, one in wanted.items()))
                page.scroll_table(100_000)
            # takes them back, whatever was decided
            try:
                self.app.click_row(runs[0])
                for _ in range(11):
                    self.app.press("u", "ArrowDown", pause=0.03)
                self.app.wait_for_decisions(0, 0, LOAD)
                other.wait_for_decisions(0, 0, LOAD)
            except (CheckError, Error):
                break  # keeps what is measured
        return {"burst_ms": late, "burst_wrong": wrong}

    def measure_team(self, times: int, runs: list[int], other: Subject) -> list[float | None]:
        """Decide on another page with its button, and time this one from the click."""
        found = []
        self.go_to(runs[0])
        for run in runs[1 : times + 1]:
            other.go_to(run)
            button = other.app.look_for_button("Keep")
            expect(button, 'the page has no button "Keep"')
            x, y = button.evaluate(MIDDLE)  # type: ignore[union-attr]

            def act(_: Tools, place: Point = (x, y)) -> float:
                tools = other.tools()
                start = time.time()
                tools.click(place)
                time.sleep(0.05)
                tools.close()
                return start

            found += self.time(["Runs"], act, lambda run=run: self.wait_for_decision(run, "Kept"))
        for run in runs[1 : times + 1]:
            other.app.click_row(run)
            other.app.click("Clear")
        self.app.wait_for_decisions(0, 0, LOAD)
        return found

    def tools(self) -> Tools:
        return Tools(self.app, self.port)


class Known:
    """What `prepare` found on an app: where the marks are, and the pictures of the drag."""

    def __init__(self, folder: Path, app: str, *, gpu: bool) -> None:
        self._place = folder / f"{app}{'-gpu' if gpu else ''}"
        self.scales: dict[str, Scale] = {}
        #: see `Subject.find_hand`
        self.hand: tuple[float, ...] = ()
        self.file = self._place.with_suffix(".json")
        if self.file.exists():
            kept = json.loads(self.file.read_text())
            self.hand = tuple(kept.pop("hand"))
            self.scales = {title: Scale(tuple(x), tuple(y)) for title, (x, y) in kept.items()}

    def keep_places(self, scales: dict[str, Scale], hand: tuple[float, float]) -> None:
        self.scales, self.hand = scales, hand
        content = {title: (scale.x, scale.y) for title, scale in scales.items()} | {"hand": hand}
        self.file.write_text(json.dumps(content))

    def _file(self, size: str, base: Limits) -> Path:
        own = "-own" if base else ""
        return self._place.with_name(f"{self._place.name}-{TOTAL[size]}{own}.npz")

    def keep_pictures(self, size: str, base: Limits, pictures: list[Pixels]) -> None:
        np.savez_compressed(self._file(size, base), *pictures)

    def forget_pictures(self, size: str, base: Limits) -> None:
        self._file(size, base).unlink(missing_ok=True)

    def has_pictures(self, size: str, base: Limits) -> bool:
        return self._file(size, base).exists()

    def pictures(self, size: str, base: Limits) -> list[Pixels]:
        with np.load(self._file(size, base)) as kept:
            return [kept[f"arr_{index}"] for index in range(len(CHARTS))]


def box_of(place: Any) -> Box:
    box = place.bounding_box()
    left, top = round(box["x"]), round(box["y"])
    return left, top, left + round(box["width"]), top + round(box["height"])


def find_delays(moments: Any, shown: Any, hands: dict[int, float]) -> list[float | None]:
    """Get, for each value of the drag, the milliseconds from the hand to the charts."""
    delays: list[float | None] = []
    for value, hand in hands.items():
        reached = np.flatnonzero((shown <= value) & (moments > 0))
        late = float(moments[reached[0]] - hand) * 1000 if len(reached) else None
        delays.append(late)
    return delays


def find_pointing(campaign: Campaign) -> tuple[Limits, list[tuple[str, int]]]:
    """Find filters that leave marks without another one near them: the charts and the runs.

    It is the same search for each app: they point at the same runs. A page has a run once only,
    since it can keep its curve.
    """
    draw = random.Random(1)  # noqa: S311 (the same filters at each run)
    best: tuple[Limits, list[tuple[str, int]]] = ({}, [])
    for _ in range(3000):
        fins = sorted(float(draw.randint(4, 16)) for _ in range(2))
        air = draw.uniform(0.5, 6)
        limits: Limits = {
            "Fins": (fins[0], fins[1]),
            "Air speed (m/s)": (round(air, 1), round(air + draw.uniform(0.1, 2), 1)),
            T: (25.0, float(draw.randint(120, 175))),
        }
        runs = np.array(select(campaign, limits), dtype=int)
        if not 4 <= len(runs) <= 150:  # noqa: PLR2004 (few enough)
            continue
        found: list[tuple[str, int]] = []
        for title in POINTS:
            known = {run for _, run in found}
            alone = [run for run in find_alone_marks(campaign, title, runs) if run not in known]
            found += [(title, run) for run in alone[: TIMES["gesture"] // 2]]
        if len(found) > len(best[1]):
            best = limits, found
    return best


def find_alone_marks(campaign: Campaign, title: str, runs: Any) -> list[int]:
    places = np.column_stack(
        [
            (campaign.columns[name][runs - 1] - FILTERS[name][0])
            / (FILTERS[name][1] - FILTERS[name][0])
            * side
            for name, side in zip(POINTS[title], INSIDE, strict=True)
        ]
    )
    is_inside = ((places > 4) & (places < np.array(INSIDE) - 4)).all(axis=1)  # noqa: PLR2004 (pixels)
    far = np.linalg.norm(places[:, None] - places[None], axis=2)
    np.fill_diagonal(far, np.inf)
    return [int(run) for run in runs[is_inside & (far.min(axis=1) > APART)]]


def find_rectangles(scale: Scale, campaign: Campaign) -> list[tuple[Point, Point]]:
    """Get rectangles by their values, each from its lowest corner to one without a mark near it."""
    found = []
    across, up = campaign.columns[M], campaign.columns[T]
    x = scale.x[0] + scale.x[1] * across
    y = scale.y[0] + scale.y[1] * up
    for low, high in (((60, 45), (480, 175)), ((100, 35), (470, 170)), ((150, 40), (490, 160)),
                      ((80, 60), (460, 175))):  # fmt: skip
        ends = [(scale.x[0] + scale.x[1] * a, scale.y[0] + scale.y[1] * b) for a, b in (low, high)]
        near = np.hypot(x - ends[1][0], y - ends[1][1])
        expect(np.nanmin(near) > 11, f"a mark is near the corner {high}")  # noqa: PLR2004 (pointed)
        found.append((ends[0], ends[1]))
    return found


# --- The parts ----------------------------------------------------------------------------------


class Session:
    """A new server, a new browser, and its pages."""

    def __init__(self, options: argparse.Namespace, browser: Browser, server: Server) -> None:
        self.options, self.browser, self.server = options, browser, server
        self.port: int = options.tools_port
        self.known = Known(options.output, options.app.name, gpu=options.gpu)
        network = NETWORKS[options.network]
        #: seconds without a change after which a picture is the final one
        self.calm = 0.7 + 2 * network.round_trip
        self.relays: list[Relay] = []

    def relay(self, network: str = "") -> Relay:
        port = urlsplit(self.server.url).port or 80
        self.relays.append(Relay(port, NETWORKS[network or self.options.network]))
        return self.relays[-1]

    def context(self) -> Any:
        return self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")

    def explorer(self, context: Any, url: str = "") -> Explorer:
        """Open a page, whose processor `film.Tools` slows during each gesture when it must."""
        app = SlowExplorer(context, "about:blank")
        app.slow = self.options.slow
        if url:
            app.page.goto(url, timeout=LOAD * 1000)
        return app

    def open(self) -> Subject:
        """Open a page on the size that is measured, once it is still."""
        relay = self.relay()
        app = self.explorer(self.context(), relay.url)
        app.wait_for_count(5000, timeout=LOAD)
        size = self.options.size
        if size != SMALL:
            app.choose("Campaign", size)
            app.wait_for_count(TOTAL[size], TOTAL[size], LOAD)
        subject = Subject(app, relay, self.port, size, self.known, calm=self.calm)
        subject.settle()
        return subject


def prepare(session: Session) -> dict[str, Any]:
    """Find where the marks are, and take the picture of each value of the drag."""
    options = session.options
    app = Explorer(session.context(), session.relay("Local").url)
    app.wait_for_count(5000, timeout=LOAD)
    is_first = options.size == SMALL and not session.known.scales
    if is_first:
        campaign = load(SMALL)
        ALONE[:] = find_alone(campaign)
        expect(check_marks(app, campaign, Report(options.output)), "no scale")
    if options.size != SMALL:
        app.choose("Campaign", options.size)
        app.wait_for_count(TOTAL[options.size], TOTAL[options.size], LOAD)
    scales = app.scales
    subject = Subject(app, session.relays[0], session.port, options.size, session.known, calm=0.7)
    if is_first:
        session.known.keep_places(scales, subject.find_hand())
    found: dict[str, Any] = {"hand": session.known.hand}
    for name, base in (("all", {}), ("own", OWN)):
        if options.only and name not in options.only:
            continue
        subject.base = base
        session.known.forget_pictures(options.size, base)
        subject.reset()
        found[name] = take_pictures(subject)
    return {"same_as_the_one_before": found}


def take_pictures(subject: Subject) -> dict[str, int]:
    """Move the handle of the drag with the keyboard, a step at a time."""
    app = subject.app
    boxes = [subject.boxes[title] for title in CHARTS]
    taken: list[list[Pixels]] = []
    with Film(app, subject.port) as camera:
        app.handles(T)[1].focus()
        camera.wait_for_calm(boxes, 0.7)
        taken.append(camera.pictures(boxes, -1)[0][1])
        count = len(subject.runs)
        for value in range(FROM - 1, TO - 1, -1):
            before, known = taken[-1], count
            camera.tools.key("ArrowLeft")
            count = len(select(subject.campaign, {**subject.base, T: (25.0, float(value))}))
            subject.wait_for_count(count)
            camera.wait_for_calm(boxes, 0.3)
            # the runs that leave take their marks away: wait for a chart that is later than the
            # text. A mark can also be under another one.
            late = time.monotonic() + 2
            while (
                count != known
                and time.monotonic() < late
                and not has_changed([(0, before), (0, camera.pictures(boxes, -1)[0][1])], 1)
            ):
                camera.wait_for_calm(boxes, 0.3)
            taken.append(camera.pictures(boxes, -1)[0][1])
        ended = float(app.handles(T)[1].evaluate(VALUE))
    expect(ended == TO, f"the arrow keys bring the handle to {ended:g}, and not to {TO}")
    subject.wait_for_runs({T: (25.0, float(TO))})
    pictures = [np.stack([one[index] for one in taken]) for index in range(len(boxes))]
    subject.known.keep_pictures(subject.size, subject.base, pictures)
    return {
        title: sum(np.array_equal(a, b) for a, b in zip(one, one[1:], strict=False))
        for title, one in zip(CHARTS, pictures, strict=True)
    }


def measure_page(session: Session) -> dict[str, Any]:  # noqa: PLR0915 (a line per gesture)
    """Measure the gestures of one page."""
    result: dict[str, Any] = {}
    clock = time.monotonic()

    def tell(part: str) -> None:
        nonlocal clock
        now = time.monotonic()
        print(f"  {part}: {now - clock:.0f} s", file=sys.stderr, flush=True)  # noqa: T201 (a script)
        clock = now

    def note(part: str, measure: Callable[[], dict[str, Any]]) -> None:
        if not session.options.only or part in session.options.only:
            try_to(part, measure)

    def try_to(part: str, measure: Callable[[], dict[str, Any]]) -> None:
        """Keep what a gesture gives, or why it fails: the next ones are measured."""
        try:
            result.update(measure())
        except FAILURES as error:
            result.setdefault("failed", {})[part] = str(error).split("\nCall log")[0].strip()
            with contextlib.suppress(Error):
                subject.app.page.screenshot(path=session.options.output / f"failed-{part}.png")
        tell(part)

    blank = get_browser_memory(session.browser)
    subject = session.open()
    result["opened_bytes"] = sum(subject.relay.sent)
    result["page_mib"] = get_browser_memory(session.browser) - blank
    tell("start")
    note("open", lambda: measure_opening(session, subject))
    if subject.size == LARGE:
        note("campaign", lambda: measure_campaign(session, subject))
    note("drag", lambda: subject.measure_drags(TIMES["drag"]))
    note("release", lambda: {"release_ms": subject.measure_releases(TIMES["release"])})
    note("selection", lambda: {"selection_ms": subject.measure_selections(TIMES["selection"])})
    note("point", lambda: subject.measure_pointing(TIMES["gesture"]))
    note("sort", lambda: {"sort_ms": subject.measure_sorts(TIMES["release"])})
    note("scroll", lambda: {"scroll_ms": subject.measure_scrolls(TIMES["far"])})
    result["used_page_mib"] = get_browser_memory(session.browser) - blank
    result["bytes"] = sum(subject.relay.sent)
    if not session.options.only or {"keys", "burst", "team"} & set(session.options.only):
        others: list[Subject] = []
        runs = [1]

        def open_other() -> dict[str, Any]:
            others.append(session.open())
            subject.reset()
            runs.extend(subject.next_runs(1, 6, 3))
            return {}

        try_to("other page", open_other)
        if others and len(runs) > 1:
            other = others[0]
            note("keys", lambda: subject.measure_keys(TIMES["gesture"], runs))
            eleven = list(range(1, 12))
            note("burst", lambda: subject.measure_bursts(TIMES["burst"], eleven, other.app))
            note("team", lambda: {"team_ms": subject.measure_team(TIMES["far"], runs, other)})
    result["errors"] = subject.app.errors
    return result


def measure_opening(session: Session, subject: Subject) -> dict[str, list[float | None]]:
    """Open pages in a new context, then again in the same one: the time to the last chart."""
    boxes = [subject.boxes[title] for title in (*CHARTS, WARM_UP)]
    first: list[float | None] = []
    again: list[float | None] = []
    for _ in range(TIMES["open"]):
        context, url = session.context(), session.relay().url
        for times in (first, again):
            app = session.explorer(context)

            def act(_: Tools, app: Explorer = app, url: str = url) -> float:
                start = time.time()
                app.page.goto(url, wait_until="commit", timeout=LOAD * 1000)
                return start

            done = film(
                app,
                session.port,
                boxes,
                act,
                lambda app=app: app.wait_for_count(5000, timeout=LOAD),
                session.calm + 0.5,
            )
            times.append(find_last(done))
            app.page.close()
        context.close()
    return {"open_first_ms": first, "open_again_ms": again}


def measure_campaign(session: Session, subject: Subject) -> dict[str, list[float | None]]:
    """Go to the large campaign on new pages, then back to the small one."""
    found: dict[str, list[float | None]] = {"campaign_ms": [], "campaign_back_ms": []}
    for _ in range(TIMES["campaign"]):
        app = session.explorer(session.context(), session.relay().url)
        app.wait_for_count(5000, timeout=LOAD)
        page = Subject(app, subject.relay, session.port, SMALL, session.known, calm=session.calm)
        page.settle()
        for name, size in (("campaign_ms", LARGE), ("campaign_back_ms", SMALL)):
            done = page.time(
                CHARTS,
                lambda _, app=app, size=size: app.choose("Campaign", size, pause=0),
                lambda app=app, size=size: app.wait_for_count(TOTAL[size], TOTAL[size], LOAD),
            )
            found[name].append(find_last(done))
            page.settle()
        app.page.context.close()
    return found


def measure_load(session: Session) -> dict[str, Any]:
    """Measure one more page beside others that work for a minute, and the server."""
    options, root = session.options, session.server.pid
    result: dict[str, Any] = {"idle_mib": memory(root)}
    subject = session.open()
    result["one_page_mib"] = memory(root)
    subject.base = OWN
    port = urlsplit(session.server.url).port or 80
    counts = [min(TOGETHER, options.users - one) for one in range(0, options.users, TOGETHER)]
    with contextlib.ExitStack() as stack:
        crowds = [stack.enter_context(Crowd(options, port, *one)) for one in enumerate(counts, 1)]
        for crowd in crowds:
            crowd.read("ready")
        result["pages_mib"] = memory(root)
        for crowd in crowds:
            crowd.say("start")
        time.sleep(1)
        begin, busy, idle = time.monotonic(), cpu(root), read_idle()
        failed: dict[str, str] = {}
        for name, measure in {
            "keys": lambda: measure_own_keys(subject),
            "drag": lambda: subject.measure_drags(FEWER["drag"]),
            "release": lambda: {"release_ms": subject.measure_releases(FEWER["release"])},
            "selection": lambda: {"selection_ms": subject.measure_selections(FEWER["far"])},
            "sort": lambda: {"sort_ms": subject.measure_sorts(FEWER["far"])},
            "scroll": lambda: {"scroll_ms": subject.measure_scrolls(FEWER["far"])},
            "point": lambda: subject.measure_pointing(FEWER["gesture"]),
        }.items():
            try:
                result |= measure()
            except FAILURES as error:
                failed[name] = str(error).split("\nCall log")[0].strip()
        time.sleep(max(begin + 60 - time.monotonic(), 0))
        took = time.monotonic() - begin
        result |= {
            "failed": failed,
            "worked_s": took,
            "server_cpus": (cpu(root) - busy) / took,
            #: the processors of the machine that were free: with none, the browsers slow it all
            "free_cpus": (read_idle() - idle) / took,
            "work_mib": memory(root),
            "decided": (subject.app.read(KEPT) or ["nothing"])[0],
        }
        for crowd in crowds:
            crowd.say("stop")
        done = [json.loads(crowd.read("{")) for crowd in crowds]
        result["bytes_per_page_s"] = sum(one["bytes"] for one in done) / options.users / took
        result["rounds"] = sum(one["rounds"] for one in done) / options.users
        subject.app.page.context.close()
    if options.users == max(USERS):
        time.sleep(60)
        result["closed_mib"] = memory(root)
    return result


def measure_own_keys(subject: Subject) -> dict[str, list[float | None]]:
    subject.reset()
    runs = [int(row[0]) for row in subject.app.rows()]
    return subject.measure_keys(FEWER["gesture"], runs)


class Crowd:
    """Pages that work, in a browser and a process of their own: see `work.py`."""

    def __init__(self, options: argparse.Namespace, port: int, number: int, pages: int) -> None:
        command = [sys.executable, str(Path(__file__).with_name("work.py")), str(port)]
        command += [str(pages), options.size, "--tools-port", str(options.tools_port + number)]
        command += ["--known", str(Known(options.output, options.app.name, gpu=options.gpu).file)]
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        with contextlib.suppress(OSError, ValueError, subprocess.TimeoutExpired):
            self._process.communicate(timeout=20)
        self._process.kill()

    def say(self, word: str) -> None:
        assert self._process.stdin is not None
        self._process.stdin.write(word + "\n")
        self._process.stdin.flush()

    def read(self, start: str) -> str:
        assert self._process.stdout is not None
        line = self._process.stdout.readline()
        expect(line.startswith(start), f'the other pages fail: "{line.strip()}"')
        return line


def read_idle() -> float:
    """Get the seconds that all the processors of the machine were free."""
    return int(Path("/proc/stat").read_text().split()[4]) / os.sysconf("SC_CLK_TCK")


def find_last(times: list[float | None]) -> float | None:
    """Get the time of the last chart. One that shows the end before the gesture ends is at 0.

    A table that does not change has no time: the charts then say. Without any, the gesture fails.
    """
    return max((max(one, 0.0) for one in times if one is not None), default=None)


def get_browser_memory(browser: Browser) -> float:
    """Get the memory of all the processes of Chromium, in MiB."""
    session = browser.new_browser_cdp_session()
    processes = session.send("SystemInfo.getProcessInfo")["processInfo"]
    session.detach()
    return memory(next(one["id"] for one in processes if one["type"] == "browser"))


FLOOR = """<!DOCTYPE html><title>Floor</title><style>body { margin: 0 }</style>
<canvas width="1200" height="800"></canvas><script>
const canvas = document.querySelector("canvas"), pen = canvas.getContext("2d");
let turn = 0;
const draw = () => {
    pen.fillStyle = `hsl(${(turn += 67) % 360} 80% 50%)`;
    pen.fillRect(0, 0, 1200, 800);
};
draw();
for (const kind of ["mousedown", "keydown"]) addEventListener(kind, draw);
addEventListener("mousemove", event => {
    if (!event.buttons) return draw();
    pen.fillStyle = "white";
    pen.fillRect(0, 0, 1200, 800);
    pen.fillStyle = "black";
    pen.fillRect(event.clientX, 0, 1200, 800);
});
</script>"""


def measure_floor(browser: Browser, options: argparse.Namespace) -> dict[str, Any]:
    """Time a page that draws a color at each gesture, at once."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    app = Explorer(context, "about:blank")
    app.page.set_content(FLOOR)
    found: dict[str, Any] = {}
    box = [(0, 0, 1200, 800)]
    for name, act in {
        "move_ms": lambda tools, turn: tools.move((300 + turn, 300)),
        "key_ms": lambda tools, _: tools.key("k"),
    }.items():
        found[name] = [
            film(
                app,
                options.tools_port,
                box,
                lambda tools, act=act, turn=turn: act(tools, turn),
                lambda: None,
                0.3,
            )[0]
            for turn in range(20)
        ]
    found["drag_ms"] = drag_floor(app, options.tools_port)
    context.close()
    return found


def drag_floor(app: Explorer, port: int) -> list[float]:
    """Drag as `measure_drag` does: the page draws a side that follows the hand."""
    first, way, moves = 100, 900, int(SECONDS * RATE)
    with Film(app, port) as camera:
        camera.tools.press((first, 300))
        app.pause(0.3)
        begin = time.time()
        for move in range(1, moves + 1):
            time.sleep(max(begin + move / RATE - time.time(), 0))
            camera.tools.move((first + way * move / moves, 300), held=True)
        took = time.time() - begin
        camera.tools.release((first + way, 300))
        app.pause(0.5)
        pictures = camera.pictures([(0, 400, 1200, 408)])
    moments = np.array([moment for moment, _ in pictures]) - begin
    sides = np.array([(one[0][4].mean(axis=1) > 128).sum() for _, one in pictures])  # noqa: PLR2004 (half)
    steps = first + way * np.arange(1, FROM - TO + 1) / (FROM - TO)
    reached = [np.flatnonzero((sides >= step - 1) & (moments > 0)) for step in steps]
    return [
        float(moments[one[0]] - (step - first) / way * took) * 1000
        for one, step in zip(reached, steps, strict=True)
        if len(one)
    ]


PARTS = {"prepare": prepare, "page": measure_page, "load": measure_load}


@contextlib.contextmanager
def launch(options: argparse.Namespace) -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[
                *ARGUMENTS,
                f"--remote-debugging-port={options.tools_port}",
                *(GPU if options.gpu else []),
            ],
            channel="chromium" if options.gpu else None,
        )
        try:
            yield browser
        finally:
            browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("part", choices=[*PARTS, "floor"])
    parser.add_argument("--app", type=Path, help="a folder with run.sh")
    parser.add_argument("--size", choices=TOTAL, default=SMALL)
    parser.add_argument("--network", choices=NETWORKS, default="Local")
    parser.add_argument("--users", type=int, choices=USERS, default=1, help="for load")
    parser.add_argument("--slow", type=int, default=0, help="slow the processor of the page")
    parser.add_argument("--only", nargs="+", help="some of the gestures of page")
    parser.add_argument("--gpu", action="store_true", help="give Chromium the graphics card")
    parser.add_argument("--tools-port", type=int, default=9333)
    parser.add_argument("--output", type=Path, default=Path("results"))
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    if options.part == "load":
        options.network = "Site"
    line: dict[str, Any] = {"part": options.part, "load": os.getloadavg()[0]}
    with launch(options) as browser:
        page = browser.new_page()
        line["renderer"] = re.sub(r"\s+", " ", page.evaluate(RENDERER))
        page.close()
        if options.part == "floor":
            line |= measure_floor(browser, options)
        else:
            options.app = options.app.absolute()
            line |= {"app": options.app.name, "size": options.size, "network": options.network}
            line |= {"users": options.users, "slow": options.slow, "gpu": options.gpu}
            begin = time.monotonic()
            with (
                tempfile.TemporaryDirectory() as data,
                serve(options.app, options.output, Path(data)) as server,
            ):
                line |= PARTS[options.part](Session(options, browser, server))
            line["took_s"] = time.monotonic() - begin
    with (options.output / "results.jsonl").open("a") as file:
        file.write(json.dumps(line) + "\n")
    print(json.dumps(line), flush=True)  # noqa: T201 (a script)


if __name__ == "__main__":
    main()
