# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pillow", "playwright==1.60.0", "scipy"]
# ///
r"""Check that an app does what `SPEC.md` says, in headless Chromium, as a user does.

Keep `campaign.py`, `page.py` and `relay.py` beside this script. Then check an app that runs, with
no decision yet, or a folder whose `run.sh` starts one:

    uv run --with playwright==1.60.0 playwright install chromium   # once
    uv run acceptance.py --url http://localhost:8000
    uv run acceptance.py --app my-app

It prints a line per check, writes `report.json` and images in `--output`, and exits with 1 when a
check fails. Only `--app` checks the restart. It finds the fields by their accessible name and their
text. In the charts of points, it finds where a run is from two runs that it shows alone.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import numpy as np
from campaign import INPUTS, RESULTS, Campaign, load
from page import AppPage, CheckError, Report, expect, serve, wait_until
from PIL import Image
from playwright.sync_api import Error, sync_playwright
from relay import NETWORKS, Relay
from scipy import ndimage

if TYPE_CHECKING:
    from collections.abc import Iterator

    from numpy.typing import NDArray
    from playwright.sync_api import Browser, BrowserContext, ElementHandle, Locator

    Pixels = NDArray[np.int16]
    Point = tuple[float, float]
    Limits = dict[str, tuple[float, float]]

SMALL, LARGE = "5,000 runs", "50,000 runs"
T, M, P, C = "Final temperature (°C)", "Mass (g)", "Pressure drop (Pa)", "Cost (€)"
#: each filter: its first and last values, and its step
FILTERS = {
    T: (25.0, 180.0, 1.0),
    M: (0.0, 500.0, 5.0),
    P: (0.0, 400.0, 5.0),
    C: (0.0, 20.0, 0.5),
    "Fins": (4.0, 30.0, 1.0),
    "Air speed (m/s)": (0.5, 8.0, 0.1),
}
MASS, PRESSURE, HEIGHTS = "Mass and temperature", "Pressure and cost", "Fin heights"
POWERS, WARM_UP = "Powers", "Warm-up"
#: the columns of the x and of the y axis of each chart of points
POINTS = {MASS: (M, T), PRESSURE: (P, C)}
CHARTS = [MASS, PRESSURE, HEIGHTS, POWERS, WARM_UP]
HEADERS = ["Run", *INPUTS, *RESULTS, "Decision"]
DECIMALS = {**{name: one[2] for name, one in INPUTS.items()}, **RESULTS}
#: seconds for the page to follow, on Local and on Far, for a large campaign, and for a colleague's
#: decision
FOLLOW, LOAD, TEAM = 15.0, 60.0, 5.0
#: a pixel changed when a color did by more than this, out of 255
CHANGED = 24
#: pixels between a mark and its place, and between a mark that the test uses and the others
NEAR, APART = 3.0, 26.0
#: the least width of the mark that stands out: 12 pixels, less its softened edges
WIDE = 10
COUNT = re.compile(r"(\d+) of (\d+) runs")
POINTED = re.compile(r"Pointed: (run (\d+)|none)")
CURRENT = re.compile(r"Current: (run (\d+)|none)")
KEPT = re.compile(r"Kept: (\d+), rejected: (\d+)")
CHANGED_BY = re.compile(r"Undo: run (\d+) was changed by someone else")
LOST = re.compile(r"offline|connect|connexion|network|unreachable", re.IGNORECASE)
NEXT = re.compile(r"^\W*(next( page)?|go to (the )?next page|›|>)\W*$", re.IGNORECASE)
PLACES = ("img", "region", "group", "figure", "application")
GROUPS = ["filters", "charts", "decisions", "large", "features"]
#: the two handles of the slider that a text labels
HANDLES = """(text, controls) => {
    for (let box = text.parentElement, up = 0; box && up < 5; box = box.parentElement, up++) {
        const after = [...box.querySelectorAll(controls)].filter(control =>
            text.compareDocumentPosition(control) & Node.DOCUMENT_POSITION_FOLLOWING);
        if (after.length >= 2) return after.slice(0, 2);
    }
    return [];
}"""
SLIDERS = "[role=slider], input[type=range]"
VALUE = "element => Number(element.getAttribute('aria-valuenow') ?? element.value)"
#: the middle of a handle. An `<input type=range>` can be as wide as the slider.
MIDDLE = """element => {
    const box = element.getBoundingClientRect();
    let x = box.left + box.width / 2;
    if (element.type === 'range' && box.width > 40) {
        const share = (element.value - element.min) / (element.max - element.min);
        x = box.left + 8 + share * (box.width - 16);
    }
    return [x, box.top + box.height / 2];
}"""
#: the second cell of the row of a run
CELL = """(table, run) => {
    for (const row of table.querySelectorAll('[role=row], tr')) {
        const cells = row.querySelectorAll(
            '[role=cell], [role=gridcell], [role=rowheader], td');
        if (cells.length > 1 && cells[0].innerText.trim() === run) return cells[1];
    }
    return null;
}"""
#: the texts of the cells of each row in view, below the headers
ROWS = """table => {
    const box = table.getBoundingClientRect(), rows = [];
    for (const row of table.querySelectorAll('[role=row], tr')) {
        const cells = [...row.querySelectorAll(
            '[role=cell], [role=gridcell], [role=rowheader], td')];
        const place = row.getBoundingClientRect(), middle = place.top + place.height / 2;
        if (cells.length && place.height && middle > Math.max(box.top, 0)
            && middle < Math.min(box.bottom, innerHeight))
            rows.push(cells.map(cell => cell.innerText.trim()));
    }
    return rows;
}"""


# --- What the campaign gives --------------------------------------------------------------------


def select(campaign: Campaign, limits: Limits) -> list[int]:
    """Get the runs inside the limits, by the name of a column. A limit can be over its end."""
    inside = np.ones(len(campaign), dtype=bool)
    for name, (low, high) in limits.items():
        if (low, high) != FILTERS[name][:2]:
            values = campaign.columns[name]
            inside &= (values >= low) & (values <= high)
    return [int(run) for run in np.flatnonzero(inside) + 1]


# --- The page -----------------------------------------------------------------------------------


@dataclass
class Scale:
    """Where the runs are in a chart of points: a pixel for each value of its axes."""

    x: tuple[float, float]
    y: tuple[float, float]

    def place(self, campaign: Campaign, title: str, run: int) -> Point:
        across, up = (campaign.columns[name][run - 1] for name in POINTS[title])
        return self.x[0] + self.x[1] * across, self.y[0] + self.y[1] * up


class Explorer(AppPage):
    """The page of a campaign explorer."""

    def __init__(self, context: BrowserContext, url: str) -> None:
        super().__init__(context, url)
        #: where the runs are in each chart of points, once `check_marks` has found it
        self.scales: dict[str, Scale] = {}

    # the texts

    def count(self) -> int:
        found = self.read(COUNT)
        expect(found, 'the page has no text such as "717 of 5000 runs"')
        return int(found[1])  # type: ignore[index]

    def wait_for_count(self, count: int, total: int = 5000, timeout: float = FOLLOW) -> None:
        wait_until(
            lambda: (now := self.read(COUNT)) and (int(now[1]), int(now[2])) == (count, total),
            lambda: (
                f'"{count} of {total} runs" expected, the page shows '
                f'"{(self.read(COUNT) or ["nothing"])[0]}"'
            ),
            timeout,
        )

    def wait_for_text(self, pattern: re.Pattern[str], text: str, timeout: float = FOLLOW) -> None:
        wait_until(
            lambda: (now := self.read(pattern)) and now[0] == text,
            lambda: f'"{text}" expected, the page shows "{(self.read(pattern) or ["nothing"])[0]}"',
            timeout,
        )

    def wait_for_decisions(self, kept: int, rejected: int, timeout: float = FOLLOW) -> None:
        self.wait_for_text(KEPT, f"Kept: {kept}, rejected: {rejected}", timeout)

    # the filters

    def handles(self, name: str) -> tuple[ElementHandle, ElementHandle]:
        """Get the lowest and the highest handle of a filter."""

        def find() -> list[ElementHandle] | None:
            named = self.page.get_by_role("slider", name=name).element_handles()
            if len(named) == 2:  # noqa: PLR2004 (the two handles)
                return named
            for text in self.shown(self.page.get_by_text(name, exact=True)):
                both = text.evaluate_handle(HANDLES, SLIDERS).get_properties().values()
                if found := [one.as_element() for one in both]:
                    return found  # type: ignore[return-value]
            return None

        found = wait_until(find, lambda: f'the page has no slider "{name}" of two handles', FOLLOW)
        lowest, highest = sorted(found, key=lambda handle: float(handle.evaluate(VALUE)))
        return lowest, highest

    def filter(self, name: str, low: float | None = None, high: float | None = None) -> None:
        """Bring the handles to their values, with the arrow keys."""
        for side, value in ((0, low), (1, high)):
            if value is None:
                continue
            for _ in range(4):  # a page can miss a key while it draws: look, and go on
                handle = self.handles(name)[side]
                left = round((value - float(handle.evaluate(VALUE))) / FILTERS[name][2])
                if not left:
                    break
                handle.focus()
                for _ in range(abs(left)):
                    self.page.keyboard.press("ArrowRight" if left > 0 else "ArrowLeft")
                with contextlib.suppress(CheckError):
                    self._wait_for_handle(name, side, value)
            self._wait_for_handle(name, side, value)

    def _wait_for_handle(self, name: str, side: int, value: float) -> None:
        def read() -> float:
            with contextlib.suppress(Error):  # the page is replacing it
                return float(self.handles(name)[side].evaluate(VALUE))
            return float("nan")

        wait_until(
            lambda: abs(read() - value) < FILTERS[name][2] / 2,
            lambda: f'the arrow keys bring a handle of "{name}" to {read():g}, not to {value:g}',
            3,
        )

    def set_filters(self, limits: Limits) -> None:
        """Bring each handle that is not at its end to its value."""
        for name, (low, high) in limits.items():
            first, last, _ = FILTERS[name]
            self.filter(name, None if low == first else low, None if high == last else high)

    # the charts

    def chart(self, title: str) -> Locator:
        def find() -> Locator | None:
            found = []
            for role in PLACES:
                found += self.shown(self.page.get_by_role(role, name=title, exact=True))
            found += self.shown(self.page.get_by_label(title, exact=True))
            boxes = [
                (box["width"] * box["height"], one) for one in found if (box := one.bounding_box())
            ]
            return max(boxes, key=lambda pair: pair[0])[1] if boxes else None

        found: Locator = wait_until(
            find, lambda: f'the page has no chart with the accessible name "{title}"', FOLLOW
        )
        return found

    def picture(self, title: str) -> Pixels:
        content = self.chart(title).screenshot()
        return np.asarray(Image.open(io.BytesIO(content)).convert("RGB")).astype(np.int16)

    def still(self, title: str) -> Pixels:
        """Get the picture of a chart once it no longer changes."""
        before = self.picture(title)
        for _ in range(40):
            self.pause(0.25)
            now = self.picture(title)
            if not find_changes(before, now).any():
                return now
            before = now
        message = f'the chart "{title}" does not stop changing'
        raise CheckError(message)

    def wait_for_change(self, title: str, before: Pixels, what: str) -> None:
        wait_until(
            lambda: find_changes(before, self.picture(title)).any(),
            lambda: f'{what} does not change the chart "{title}"',
            FOLLOW,
        )

    def move_to(self, title: str, place: Point) -> None:
        box = self.chart(title).bounding_box()
        assert box is not None
        self.page.mouse.move(box["x"] + place[0], box["y"] + place[1], steps=4)

    def leave_charts(self) -> None:
        self.page.mouse.move(2, 2, steps=3)

    def drag(self, title: str, start: Point, end: Point) -> None:
        self.move_to(title, start)
        self.page.mouse.down()
        box = self.chart(title).bounding_box()
        assert box is not None
        self.page.mouse.move(box["x"] + end[0], box["y"] + end[1], steps=12)
        self.page.mouse.up()
        self.leave_charts()

    # the table

    def table(self) -> Locator:
        def find() -> Locator | None:
            for role in ("grid", "table", "treegrid"):
                if shown := self.shown(self.page.get_by_role(role, name="Runs", exact=True)):
                    return shown[0]
            for box in self.shown(self.page.get_by_label("Runs", exact=True)):
                if holds_rows(box):
                    return box
            # a box named another way than by a label, such as a `<fieldset>` by its `<legend>`
            boxes = [self.page.get_by_role(role, name="Runs", exact=True) for role in PLACES]
            if named := [box for one in boxes for box in self.shown(one) if holds_rows(box)]:
                return named[0]
            for role in ("grid", "table", "treegrid"):
                if shown := self.shown(self.page.get_by_role(role)):
                    return max(shown, key=lambda one: one.locator("[role=row], tr").count())
            return None

        found: Locator = wait_until(find, lambda: 'the page has no table "Runs"', FOLLOW)
        return found

    def rows(self) -> list[list[str]]:
        found: list[list[str]] = self.table().evaluate(ROWS)
        return [row for row in found if row[0].isdigit()]

    def scroll_table(self, up: float) -> None:
        box = self.table().bounding_box()
        assert box is not None
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.page.mouse.wheel(0, -up)
        self.pause(0.2)

    def all_rows(self) -> dict[int, list[str]]:
        """Read the table to its end, with the wheel, then the button of the next page."""
        self.scroll_table(100_000)
        rows: dict[int, list[str]] = {}
        still = 0
        while still < 3:  # noqa: PLR2004 (a page can be late)
            known = len(rows)
            for row in self.rows():
                rows.setdefault(int(row[0]), row)
            self.scroll_table(-120)
            still = 0 if len(rows) > known else still + 1
            if still == 2 and (button := self._next_page()):  # noqa: PLR2004 (the end of a page)
                button.click()
                self.pause(0.5)
        return rows

    def _next_page(self) -> Locator | None:
        for button in self.shown(self.page.get_by_role("button", name=NEXT)):
            if button.is_enabled():
                return button
        return None

    def sort_by(self, name: str) -> None:
        self.table().get_by_role("columnheader", name=name).first.click()
        self.pause()

    def click_row(self, run: int) -> None:
        def click() -> bool:
            cell = self.table().evaluate_handle(CELL, str(run)).as_element()
            if cell is None:
                return False
            with contextlib.suppress(Error):  # the page has just replaced the row
                cell.click(timeout=2000)
                return True
            return False

        wait_until(click, lambda: f"the table shows no row for the run {run}", FOLLOW)
        self.wait_for_text(CURRENT, f"Current: run {run}")

    def click_often(self, name: str, times: int) -> None:
        """Click a button quickly, as many times as it should take."""
        for time_ in range(times):
            button = self.look_for_button(name)
            is_ready = button is not None and button.is_enabled()
            expect(is_ready, f'"{name}" takes {time_} clicks, and not {times}')
            button.click()  # type: ignore[union-attr]

    def press(self, *keys: str, pause: float = 0.05) -> None:
        for key in keys:
            self.page.keyboard.press(key)
            self.pause(pause)


def find_changes(before: Pixels, after: Pixels) -> NDArray[np.bool_]:
    if before.shape != after.shape:
        return np.ones(after.shape[:2], dtype=bool)
    changed: NDArray[np.bool_] = np.abs(before - after).max(axis=2) > CHANGED
    return changed


def holds_rows(box: Locator) -> bool:
    return bool(box.evaluate("box => box.querySelector('[role=row], tr') !== null"))


def find_mark(before: Pixels, after: Pixels, what: str) -> Point:
    """Get the middle of the only mark that differs between two pictures."""
    changes = find_changes(before, after)
    _, count = ndimage.label(ndimage.binary_dilation(changes, iterations=2))
    expect(count == 1, f"{what}: {count} places of the chart change, and not one")
    row, column = ndimage.center_of_mass(changes)
    return float(column), float(row)


def changes_at(before: Pixels, after: Pixels, place: Point, reach: int = 14) -> tuple[int, int]:
    """Get the width and the height of what changed around a place."""
    left, top = max(int(place[0]) - reach, 0), max(int(place[1]) - reach, 0)
    around = find_changes(before, after)[top : top + 2 * reach, left : left + 2 * reach]
    rows, columns = np.nonzero(around)
    if not len(rows):
        return 0, 0
    return int(np.ptp(columns)) + 1, int(np.ptp(rows)) + 1


# --- The checks ---------------------------------------------------------------------------------


def check_first_page(app: Explorer, report: Report, output: Path) -> None:
    with report.check("First page", app):
        expect(app.page.title() == "Campaign explorer", f'the title is "{app.page.title()}"')
        app.wait_for_count(5000, timeout=LOAD)
        for pattern, text in ((POINTED, "Pointed: none"), (CURRENT, "Current: none")):
            app.wait_for_text(pattern, text)
        app.wait_for_decisions(0, 0)
        for title in CHARTS:
            app.chart(title)
        for name in FILTERS:
            low, high = (float(handle.evaluate(VALUE)) for handle in app.handles(name))
            expect(
                (low, high) == FILTERS[name][:2],
                f'the handles of "{name}" are at {low:g}, {high:g}',
            )
        for name in ("Reset filters", "Keep", "Reject", "Clear", "Undo", "Redo"):
            expect(app.look_for_button(name), f'the page has no button "{name}"')
        expect(app.rows(), 'the table "Runs" shows no row')
        expect(app.rows()[0][0] == "1", "the table does not open at the run 1")
    with contextlib.suppress(Error):
        app.page.screenshot(path=output / "first-page.png")


def check_filters(app: Explorer, report: Report, name: str = "Filters") -> None:
    with report.check(name, app):
        before = {title: app.still(title) for title in (MASS, PRESSURE, HEIGHTS, POWERS)}
        drag_filter(app, before)
        app.click("Reset filters")
        app.wait_for_count(5000)
        app.filter(T, high=60)
        app.wait_for_count(1948)
        app.filter(M, high=150)
        app.wait_for_count(717)
        app.filter(P, high=50)
        app.wait_for_count(182)
        for title, picture in before.items():
            app.wait_for_change(title, picture, "a filter")
        # bounds, on a filter whose steps are not exact in floating point
        app.click("Reset filters")
        app.wait_for_count(5000)
        app.filter("Air speed (m/s)", low=1.2)
        speeds = load(SMALL).columns["Air speed (m/s)"]
        app.wait_for_count(int((np.round(speeds, 2) >= 1.2).sum()))  # noqa: PLR2004 (the filter)
        app.click("Reset filters")
        app.wait_for_count(5000)
        for title, picture in before.items():
            expect(
                find_changes(picture, app.still(title)).mean() < 0.002,  # noqa: PLR2004 (text)
                f'"Reset filters" does not bring back the chart "{title}"',
            )


def drag_filter(app: Explorer, before: dict[str, Pixels]) -> None:
    """Drag a handle, look at the page while it is held, then release it."""
    first = [row[0] for row in app.rows()]
    lowest, highest = app.handles(T)
    x, y = highest.evaluate(MIDDLE)
    start = lowest.evaluate(MIDDLE)[0]
    app.page.mouse.move(x, y)
    app.page.mouse.down()
    for step in range(1, 31):
        app.page.mouse.move(x + (start - x) * 0.78 * step / 30, y)
        app.pause(0.016)
    try:
        wait_until(
            lambda: 0 < app.count() < 4000,  # noqa: PLR2004 (about 1,900)
            lambda: f"the count stays at {app.count()} while a handle is dragged",
            FOLLOW,
        )
        for title, picture in before.items():
            app.wait_for_change(title, picture, "a handle that is held")
        wait_until(
            lambda: [row[0] for row in app.rows()] != first,
            lambda: "the table does not change while a handle is held",
            FOLLOW,
        )
    finally:
        app.page.mouse.up()
        app.leave_charts()

    def is_right() -> bool:
        high = float(app.handles(T)[1].evaluate(VALUE))
        return app.count() == len(select(load(SMALL), {T: (25.0, high)}))

    wait_until(is_right, lambda: "the count is not the one of the last value of the drag", FOLLOW)


def check_marks(app: Explorer, campaign: Campaign, report: Report) -> bool:
    """Find where the runs are, from two that show alone, and check with other ones."""
    with report.check("Marks", app):
        scales: dict[str, dict[int, Point]] = {title: {} for title in POINTS}
        for limits in ALONE:
            (run,) = select(campaign, limits)
            app.click("Reset filters")
            app.set_filters(limits)
            app.wait_for_count(1)
            shown = {title: app.still(title) for title in POINTS}
            app.filter(T, high=25)
            app.wait_for_count(0)
            for title in POINTS:
                empty = app.still(title)
                scales[title][run] = find_mark(empty, shown[title], f'the run {run} in "{title}"')
        for title, places in scales.items():
            one, two = places
            across, up = (campaign.columns[name] for name in POINTS[title])
            slopes = [
                (places[two][axis] - places[one][axis]) / (values[two - 1] - values[one - 1])
                for axis, values in enumerate((across, up))
            ]
            app.scales[title] = Scale(
                (places[one][0] - slopes[0] * across[one - 1], slopes[0]),
                (places[one][1] - slopes[1] * up[one - 1], slopes[1]),
            )
            expect(slopes[0] > 0 > slopes[1], f'the axes of "{title}" do not go right and up')
        check_places(app, campaign)
    return len(app.scales) == len(POINTS)


def check_places(app: Explorer, campaign: Campaign) -> None:
    """Check that the marks of a few runs are where the scales of the two others say."""
    runs = select(campaign, FEW)
    app.click("Reset filters")
    app.set_filters(FEW)
    app.wait_for_count(len(runs))
    shown = {title: app.still(title) for title in POINTS}
    app.filter(T, high=25)
    app.wait_for_count(0)
    for title in POINTS:
        changes = find_changes(app.still(title), shown[title])
        rows, columns = np.nonzero(changes)
        places = np.array([app.scales[title].place(campaign, title, run) for run in runs])
        marks = np.column_stack([columns, rows]).astype(float)
        far = np.linalg.norm(marks[:, None] - places[None], axis=2)
        expect(len(marks), f'the runs shown have no color of their own in "{title}"')
        missing = [run for run, near in zip(runs, far.min(axis=0), strict=True) if near > NEAR]
        expect(not missing, f'"{title}" has no mark at the place of the runs {missing[:5]}')
        stray = far.min(axis=1) > 12  # noqa: PLR2004 (a large mark)
        expect(not stray.any(), f'"{title}" has marks where none of the runs shown is')


#: filters that leave one run each, far apart in both charts: `find_alone` fills it
ALONE: list[Limits] = []
#: filters that leave 40 light and cool runs, for the table
FEW: Limits = {T: (25.0, 50.0), M: (0.0, 120.0), P: (0.0, 50.0)}
#: filters that leave 4 runs far from each other in both charts, for the pointer
SPREAD: Limits = {T: (25.0, 165.0), P: (250.0, 400.0), "Air speed (m/s)": (0.5, 2.0)}
#: filters that leave 37 runs all over the charts, for the selection
WIDELY: Limits = {"Fins": (17.0, 17.0), "Air speed (m/s)": (3.0, 4.5)}


def find_alone(campaign: Campaign) -> list[Limits]:
    """Find two sets of filters that leave one run: a light and hot one, and the opposite."""
    values = {name: campaign.columns[name] for name in (T, M, P, C)}
    has_results = ~np.isnan(values[M])
    found = []
    for light in (True, False):
        # the run that no other one beats on the mass, among those of one side of the pressure
        side = has_results & ((values[P] > 250) if light else (values[P] < 60))  # noqa: PLR2004
        masses = np.where(side, values[M], np.inf if light else -np.inf)
        order = np.argsort(masses)
        for index in order if light else order[::-1]:
            mass, pressure = values[M][index], values[P][index]
            limits = {
                M: (0.0, float(np.ceil(mass / 5) * 5)) if light
                else (float(np.floor(mass / 5) * 5), 500.0),
                P: (float(np.floor(pressure / 5) * 5), 400.0) if light
                else (0.0, float(np.ceil(pressure / 5) * 5)),
            }  # fmt: skip
            if select(campaign, limits) == [int(index) + 1]:
                found.append(limits)
                break
    expect(len(found) == 2, "no filters leave one run alone")  # noqa: PLR2004 (light and heavy)
    return found


def find_rectangle(
    app: Explorer, campaign: Campaign, wide: list[int], runs: list[int]
) -> tuple[Point, Point, set[int]]:
    """Find a rectangle with a part of `runs` and of `wide` inside, and no mark near its sides."""
    wide = [run for run in wide if not np.isnan(campaign.columns[M][run - 1])]
    places = np.array([app.scales[MASS].place(campaign, MASS, run) for run in wide])
    is_first = np.isin(wide, runs)
    draws = np.random.default_rng(1).uniform(
        places.min(axis=0) - 8, places.max(axis=0) + 8, (20_000, 2, 2)
    )
    draws.sort(axis=1)
    for start, end in draws:
        within = ((places > start) & (places < end)).all(axis=1)
        grown = ((places > start - 4) & (places < end + 4)).all(axis=1)
        shrunk = ((places > start + 4) & (places < end - 4)).all(axis=1)
        if (
            (grown == shrunk).all()
            and (end - start).min() > 25  # noqa: PLR2004 (a clear drag)
            and 3 <= (within & is_first).sum() < is_first.sum()  # noqa: PLR2004 (a few)
            and (within & ~is_first).any()
            and not within.all()
        ):
            inside = {run for run, is_in in zip(wide, within, strict=True) if is_in}
            return (start[0], start[1]), (end[0], end[1]), inside
    message = "the test finds no rectangle"
    raise CheckError(message)


def check_selection(app: Explorer, campaign: Campaign, report: Report) -> None:
    with report.check("Selection", app):
        app.click("Reset filters")
        app.set_filters(WIDELY)
        wide = select(campaign, WIDELY)
        app.wait_for_count(len(wide))
        # the test draws the rectangle with a filter more, which it then opens
        runs = select(campaign, {**WIDELY, P: (0.0, 100.0)})
        app.filter(P, high=100)
        app.wait_for_count(len(runs))
        start, end, within = find_rectangle(app, campaign, wide, runs)
        others = {title: app.still(title) for title in (PRESSURE, HEIGHTS, POWERS)}
        app.drag(MASS, start, end)
        app.wait_for_count(len(within & set(runs)))
        for title, before in others.items():
            app.wait_for_change(title, before, "a selection")
        shown = {int(row[0]) for row in app.all_rows().values()}
        expect(shown == within & set(runs), "the table does not show the runs of the selection")
        # it is a range of values: a filter that opens gives back the runs inside it
        app.filter(P, high=400)
        app.wait_for_count(len(within))
        app.move_to(MASS, ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2))
        app.page.mouse.down()
        app.page.mouse.up()
        app.leave_charts()
        app.wait_for_count(len(wide))
    app.click("Reset filters")


def find_apart(app: Explorer, campaign: Campaign, title: str, runs: list[int]) -> list[int]:
    """Get the runs whose marks have no other one shown near them, in both charts."""
    apart = []
    for run in runs:
        for chart in (title, *(one for one in POINTS if one != title)):
            here = np.array(app.scales[chart].place(campaign, chart, run))
            others = np.array(
                [app.scales[chart].place(campaign, chart, one) for one in runs if one != run]
            )
            if np.linalg.norm(others - here, axis=1).min() < APART:
                break
        else:
            apart.append(run)
    return apart


def check_pointed(app: Explorer, campaign: Campaign, report: Report) -> None:
    runs = select(campaign, SPREAD)
    with report.check("Pointed run", app):
        app.click("Reset filters")
        app.set_filters(SPREAD)
        app.wait_for_count(len(runs))
        app.leave_charts()
        apart = find_apart(app, campaign, MASS, runs)
        expect(len(apart) > 1, "the test finds no mark apart from the others")
        for title, other, run in (
            (MASS, PRESSURE, apart[0]),
            (PRESSURE, MASS, apart[-1]),
        ):
            before = {one: app.still(one) for one in (other, WARM_UP)}
            place = app.scales[title].place(campaign, title, run)
            app.move_to(title, (place[0] + 3, place[1] + 3))
            app.wait_for_text(POINTED, f"Pointed: run {run}")
            app.wait_for_change(WARM_UP, before[WARM_UP], "a pointed run")
            there = app.scales[other].place(campaign, other, run)
            wait_until(
                lambda there=there, other=other, before=before: (
                    min(changes_at(before[other], app.picture(other), there)) >= WIDE
                ),
                lambda other=other, run=run: (
                    f"the mark of the pointed run {run} does not stand out "
                    f'by 12 pixels in "{other}"'
                ),
                FOLLOW,
            )
            app.leave_charts()
            app.wait_for_text(POINTED, "Pointed: none")


def check_current(app: Explorer, campaign: Campaign, report: Report) -> None:
    runs = select(campaign, SPREAD)
    with report.check("Current run", app):
        app.click("Reset filters")
        app.set_filters(SPREAD)
        app.wait_for_count(len(runs))
        before = {title: app.still(title) for title in (*POINTS, WARM_UP)}
        run = find_apart(app, campaign, MASS, runs)[-1]
        app.click_row(run)
        app.leave_charts()
        app.wait_for_change(WARM_UP, before[WARM_UP], "the current run")
        for title in POINTS:
            place = app.scales[title].place(campaign, title, run)
            wait_until(
                lambda title=title, place=place: (
                    min(changes_at(before[title], app.picture(title), place)) >= WIDE
                ),
                lambda title=title: (
                    f"the mark of the current run {run} does not stand out by "
                    f'12 pixels in "{title}"'
                ),
                FOLLOW,
            )
        app.filter(T, high=25)
        app.wait_for_text(CURRENT, "Current: none")
    app.click("Reset filters")


def column(app: Explorer, index: int) -> list[str]:
    return [row[index] for row in app.rows()]


def check_sort(app: Explorer, campaign: Campaign, report: Report) -> None:
    with report.check("Sort", app):
        app.click("Reset filters")
        app.wait_for_count(5000)
        masses = campaign.columns[M]
        at = HEADERS.index(M)
        for way, wanted in ((1, np.nanmin(masses)), (-1, np.nanmax(masses))):
            app.sort_by(M)

            def is_sorted(way: int = way, wanted: float = wanted) -> bool:
                shown = column(app, at)
                if not all(shown):
                    return False
                values = [float(one.replace(",", ".")) for one in shown]
                return abs(values[0] - wanted) < 0.01 and values == sorted(  # noqa: PLR2004
                    values, reverse=way < 0
                )

            wait_until(
                is_sorted,
                lambda wanted=wanted: (
                    f'"{M}" sorted should start at {wanted:g}, '
                    f"and the table shows {column(app, at)[:4]}"
                ),
                FOLLOW,
            )
        for row in app.rows():
            check_row(row, campaign)
        app.sort_by("Run")
        wait_until(
            lambda: column(app, 0)[:1] == ["1"],
            lambda: f'"Run" sorted starts at {column(app, 0)[:1]}',
            FOLLOW,
        )
        for row in app.rows():
            check_row(row, campaign)


def check_row(row: list[str], campaign: Campaign) -> None:
    expect(len(row) == len(HEADERS), f"a row has {len(row)} cells, and not {len(HEADERS)}")
    run = int(row[0])
    for name, text in zip(HEADERS[1:-1], row[1:-1], strict=True):
        value = campaign.columns[name][run - 1]
        wanted = "" if np.isnan(value) else f"{value:.{DECIMALS[name]}f}"
        # "7.5" and "7.50" are the same, and "12.0" fins are not "12"
        is_same = text == wanted or (
            bool(wanted and text) and DECIMALS[name] and float(text) == float(wanted)
        )
        expect(is_same, f'the run {run} has "{text}" for "{name}", and not "{wanted}"')


def show_few(app: Explorer, campaign: Campaign) -> list[int]:
    """Leave a few runs in the table, in their order, and none current."""
    runs = select(campaign, FEW)
    app.click("Reset filters")
    app.set_filters(FEW)
    app.wait_for_count(len(runs))
    app.scroll_table(100_000)
    return runs


def expect_decisions(app: Explorer, wanted: dict[int, str], where: str) -> None:
    """Check the decisions of all the runs in the table."""

    def find_wrong() -> list[str]:
        rows = app.all_rows()
        return [
            f'the run {run} is "{row[-1]}" and not "{wanted.get(run, "")}"'
            for run, row in rows.items()
            if (row[-1] if row[-1] in {"Kept", "Rejected"} else "") != wanted.get(run, "")
        ] + [f"the run {run} is not in the table" for run in wanted if run not in rows]

    wait_until(lambda: not find_wrong(), lambda: f"on {where}, {', '.join(find_wrong()[:3])}", TEAM)


def check_decisions(
    app: Explorer, other: Explorer, campaign: Campaign, report: Report, network: str = ""
) -> None:
    """Decide with the keyboard, take back, and give again. `other` is a second page."""
    runs = show_few(app, campaign)
    show_few(other, campaign)
    wanted = {}
    with report.check(f"Keyboard{network}", app):
        app.click_row(runs[0])
        for _ in range(10):
            app.press("ArrowDown", "k", "ArrowDown", "r")
        for index, run in enumerate(runs[1:21]):
            wanted[run] = "Rejected" if index % 2 else "Kept"
        app.wait_for_text(CURRENT, f"Current: run {runs[20]}")
        app.wait_for_decisions(10, 10)
        expect_decisions(app, wanted, "the page")
        other.wait_for_decisions(10, 10)
        expect_decisions(other, wanted, "a second page")
    with report.check(f"Undo{network}", app):
        app.click_often("Undo", 20)
        app.wait_for_decisions(0, 0)
        other.wait_for_decisions(0, 0)
        app.click_often("Redo", 20)
        app.wait_for_decisions(10, 10)
        other.wait_for_decisions(10, 10)
        expect_decisions(other, wanted, "a second page")
        app.press("Control+z", pause=0.3)
        app.wait_for_decisions(10, 9)
        app.press("Control+Shift+z", pause=0.3)
        app.wait_for_decisions(10, 10)
        # another page changes the last run: its decision stays, and the step before comes back
        last = runs[20]
        other.scroll_table(100_000)
        other.click_row(runs[0])
        other.press(*["ArrowDown"] * 20)
        other.wait_for_text(CURRENT, f"Current: run {last}")
        other.press("u", "k")
        app.wait_for_decisions(11, 9)
        app.click("Undo")
        app.wait_for_text(CHANGED_BY, f"Undo: run {last} was changed by someone else")
        app.wait_for_decisions(11, 9)
        app.click("Undo")
        app.wait_for_decisions(10, 9)
        app.click("Redo")
        app.wait_for_decisions(11, 9)
        other.wait_for_decisions(11, 9)
    clear_decisions(app, other, runs)


def clear_decisions(app: Explorer, other: Explorer, runs: list[int]) -> None:
    """Leave no decision for the next check, whatever the last one did.

    A page can show a decision before it sends it: `other` tells that the server has them all.
    """
    with contextlib.suppress(CheckError, Error):
        app.scroll_table(100_000)
        app.click_row(runs[0])
        for _ in range(21):
            app.press("u", "ArrowDown", pause=0.03)
        app.wait_for_decisions(0, 0)
        other.wait_for_decisions(0, 0, 30)


def check_team(app: Explorer, other: Explorer, campaign: Campaign, report: Report) -> None:
    with report.check("Team", app):
        runs = show_few(app, campaign)
        show_few(other, campaign)
        other.click_row(runs[2])
        other.scroll_table(-150)
        other.leave_charts()
        rows = column(other, 0)
        run = runs[4]
        before = other.still(MASS)
        app.click_row(run)
        app.click("Keep")
        app.wait_for_decisions(1, 0)
        other.wait_for_decisions(1, 0, TEAM)
        place = app.scales[MASS].place(campaign, MASS, run)
        wait_until(
            lambda: any(changes_at(before, other.picture(MASS), place)),
            lambda: f'the decision of a colleague does not show in "{MASS}"',
            FOLLOW,
        )
        other.wait_for_text(CURRENT, f"Current: run {runs[2]}")
        expect(other.count() == len(runs), "a colleague's decision changes the filters")
        expect(column(other, 0) == rows, "a colleague's decision moves the table")
        app.click("Clear")
        app.wait_for_decisions(0, 0)
        other.wait_for_decisions(0, 0)
    clear_decisions(app, other, select(campaign, FEW))


def check_large(app: Explorer, report: Report) -> None:
    with report.check("Large campaign", app):
        app.choose("Campaign", LARGE)
        app.wait_for_count(50_000, 50_000, LOAD)
        app.filter(T, high=60)
        app.wait_for_count(19_314, 50_000)
        app.filter(M, high=150)
        app.wait_for_count(7078, 50_000)
        app.choose("Campaign", SMALL)
        app.wait_for_count(5000, timeout=LOAD)


# --- The features -------------------------------------------------------------------------------


@contextlib.contextmanager
def feature(report: Report, app: Explorer, name: str, *, is_there: bool) -> Iterator[None]:
    """Check a feature that the page has, and note it."""
    if not is_there:
        report.features[name] = "absent"
        report.say(f"      {name}: absent")
        with contextlib.suppress(CheckError, Error, TypeError, ValueError, IndexError):
            yield
        return
    failed = report.failed
    with report.check(name, app):
        yield
    report.features[name] = "wrong" if report.failed > failed else "present"


def check_features(
    app: Explorer, other: Explorer, campaign: Campaign, report: Report, relay: Relay
) -> None:
    runs = select(campaign, {T: (25.0, 60.0)})
    app.click("Reset filters")
    before = app.page.url
    app.filter(T, high=60)
    app.wait_for_count(len(runs))
    app.pause(1)
    button = app.look_for_button("Copy link")
    link = app.page.url if app.page.url != before else ""
    with feature(report, app, "Copy link", is_there=bool(button or link)):
        if button:
            button.click()
            app.pause(0.5)
            link = str(app.page.evaluate("navigator.clipboard.readText()"))
        shared = Explorer(app.page.context, link)
        try:
            shared.wait_for_count(len(runs), timeout=LOAD)
        finally:
            shared.page.close()
    button = app.look_for_button("Download CSV")
    with feature(report, app, "Download CSV", is_there=bool(button)):
        app.sort_by(M)
        first = column(app, 0)
        with app.page.expect_download() as waiting:
            button.click()  # type: ignore[union-attr]
        text = Path(waiting.value.path()).read_text(encoding="utf-8-sig")
        lines = list(csv.DictReader(io.StringIO(text)))
        expect(list(lines[0]) == HEADERS, f"the header is {', '.join(lines[0])}")
        found = [int(float(line["Run"])) for line in lines]
        expect(sorted(found) == runs, f"the file has {len(found)} runs, and not {len(runs)}")
        expect([str(run) for run in found[: len(first)]] == first, "the order is another one")
        for line in lines[:50]:
            value = campaign.columns[M][int(float(line["Run"])) - 1]
            expect(abs(float(line[M]) - value) < 0.051, f"{M} is {line[M]}, and not {value}")  # noqa: PLR2004
        app.sort_by("Run")
    parallel = bool(app.shown(app.page.get_by_label("Parallel axes", exact=True)))
    report.features["Parallel axes"] = "present, for a person to check" if parallel else "absent"
    report.say(f"      Parallel axes: {report.features['Parallel axes']}")
    check_cut(app, other, campaign, report, relay)


def check_cut(
    app: Explorer, other: Explorer, campaign: Campaign, report: Report, relay: Relay
) -> None:
    try:
        runs = show_few(app, campaign)
        app.click_row(runs[0])
    except (CheckError, Error) as error:
        report.features["Cut connection"] = "not checked"
        report.say(f"      Cut connection: not checked: {error}")
        return
    known = {one.text_content() for one in app.shown(app.page.get_by_text(LOST))}
    relay.cut(off=True)
    end = time.monotonic() + 10
    says = False
    # the button, which each app has: the keys are a feature of their own
    app.click_often("Keep", 1)
    while time.monotonic() < end:
        now = {one.text_content() for one in app.shown(app.page.get_by_text(LOST))}
        says = says or bool(now - known)
        app.pause(0.5)
    relay.cut(off=False)
    arrived = True
    try:
        other.wait_for_decisions(1, 0, 20)
    except CheckError:
        arrived = False
    state = "present" if says and arrived else "absent"
    says_it = "says it" if says else "says nothing"
    report.features["Cut connection"] = state
    report.say(
        f"      Cut connection: {state}: the page {says_it}, and the decisions "
        f"{'arrive' if arrived else 'are lost'}"
    )
    clear_decisions(app, other, runs)


def check_restart(app: Explorer, campaign: Campaign, report: Report, url: str) -> None:
    """Look, after a restart, at a new page, then at the one that was open."""
    runs = select(campaign, FEW)
    with report.check("Restart", app):
        fresh = Explorer(app.page.context, url)
        try:
            fresh.wait_for_decisions(1, 0, LOAD)
            show_few(fresh, campaign)
            expect_decisions(fresh, {runs[1]: "Kept"}, "a new page")
        finally:
            fresh.page.close()
    with contextlib.suppress(CheckError, Error):
        app.pause(3)
        try:
            app.filter(T, high=45)
            app.wait_for_count(len(select(campaign, {**FEW, T: (25.0, 45.0)})))
            state = "still works"
        except (CheckError, Error):
            state = "no longer follows a filter"
        report.features["Page open during a restart"] = state
        report.say(f"      Page open during a restart: {state}")


# --- The run ------------------------------------------------------------------------------------


class Pages:
    """The pages of the test, each with its relay, and what they asked and logged."""

    def __init__(self, browser: Browser, port: int, report: Report) -> None:
        self.browser, self.port, self.report = browser, port, report
        self.opened: list[tuple[Explorer, Relay]] = []

    def open(self, network: str = "Local") -> tuple[Explorer, Relay]:
        relay = Relay(self.port, NETWORKS[network])
        context = self.browser.new_context(
            viewport={"width": 1440, "height": 900},
            accept_downloads=True,
            permissions=["clipboard-read", "clipboard-write"],
        )
        context.route(
            lambda url: urlsplit(url).hostname not in {"localhost", "127.0.0.1"},
            lambda route: route.abort(),
        )
        app = Explorer(context, relay.url)
        self.opened.append((app, relay))
        app.wait_for_count(5000, timeout=LOAD)
        return app, relay

    def close(self) -> None:
        for app, relay in self.opened:
            self.report.outside |= app.outside
            self.report.errors += app.errors
            with contextlib.suppress(Error):
                app.page.context.close()
            relay.close()
        self.opened.clear()


def check_app(  # noqa: C901 (a line per check)
    pages: Pages, report: Report, only: list[str], output: Path, *, is_far: bool
) -> None:
    campaign = load(SMALL)
    ALONE[:] = find_alone(campaign)
    app, relay = pages.open()
    check_first_page(app, report, output)
    if "filters" in only:
        check_filters(app, report)
        check_sort(app, campaign, report)
    has_marks = False
    if {"charts", "decisions"} & set(only):
        has_marks = check_marks(app, campaign, report)
    if "charts" in only and has_marks:
        check_selection(app, campaign, report)
        check_pointed(app, campaign, report)
        check_current(app, campaign, report)
    other = None
    if {"decisions", "features"} & set(only):
        other, _ = pages.open()
    if "decisions" in only and other:
        check_decisions(app, other, campaign, report)
        if has_marks:
            other.scales = app.scales
            check_team(app, other, campaign, report)
    if "large" in only:
        check_large(app, report)
    if "features" in only and other:
        check_features(app, other, campaign, report, relay)
    if is_far and {"filters", "decisions"} & set(only):
        far, _ = pages.open("Far")
        if "filters" in only:
            check_filters(far, report, "Filters on Far")
        if "decisions" in only and other:
            check_decisions(far, other, campaign, report, " on Far")


def check_network(pages: Pages, report: Report) -> None:
    pages.close()
    with report.check("Network"):
        expect(not report.outside, f"the page asks for {', '.join(sorted(report.outside))}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--url", help="the address of an app that runs, on localhost")
    where.add_argument("--app", type=Path, help="a folder whose run.sh starts the app")
    parser.add_argument("--output", type=Path, default=Path("acceptance"))
    parser.add_argument("--only", nargs="+", choices=GROUPS, default=GROUPS, help="some checks")
    parser.add_argument("--local", action="store_true", help="leave out the checks on Far")
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    report = Report(options.output)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        if options.url:
            pages = Pages(browser, urlsplit(options.url).port or 80, report)
            try:
                check_app(pages, report, options.only, options.output, is_far=not options.local)
            finally:
                check_network(pages, report)
        else:
            check_folder(browser, options, report)
        browser.close()
    report.write()
    for error in dict.fromkeys(report.errors):
        report.say(f"note  JavaScript error: {error}")
    report.say(f"{len(report.results) - report.failed} checks passed, {report.failed} failed")
    return bool(report.failed)


def check_folder(browser: Browser, options: argparse.Namespace, report: Report) -> None:
    with tempfile.TemporaryDirectory() as data:
        with serve(options.app, options.output, Path(data)) as server:
            port = urlsplit(server.url).port or 80
            pages = Pages(browser, port, report)
            try:
                check_app(pages, report, options.only, options.output, is_far=not options.local)
                pages.close()
                app, relay = pages.open()
                with report.check("Decision before a restart", app):
                    runs = show_few(app, load(SMALL))
                    app.click_row(runs[1])
                    # the button, not the key: this check is about what a restart keeps
                    app.click("Keep")
                    app.wait_for_decisions(1, 0)
                    app.pause(1)
            except BaseException:
                pages.close()
                raise
        with serve(options.app, options.output, Path(data), port):
            try:
                check_restart(app, load(SMALL), report, relay.url)
            finally:
                check_network(pages, report)


if __name__ == "__main__":
    sys.exit(main())
