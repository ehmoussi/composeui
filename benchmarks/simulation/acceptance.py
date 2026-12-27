# /// script
# requires-python = ">=3.12"
# dependencies = ["attrs", "numpy", "playwright==1.60.0"]
# ///
r"""Check that an app does what `SPEC.md` says, in headless Chromium, as a user does.

Put `thermal.py` beside this script, or give its path with `--model`. Then check an app that
runs, or a folder whose `run.sh` starts one:

    uv run --with playwright==1.60.0 playwright install chromium   # once
    uv run acceptance.py --url http://localhost:8000
    uv run acceptance.py --app my-app

It prints a line per check, writes `report.json` and screenshots in `--output`, and exits with 1
when a check fails. It finds the widgets by their accessible name and their text, never by the
classes or the tags of a framework.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import importlib.util
import itertools
import json
import math
import os
import re
import signal
import socket
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import numpy as np
from playwright.sync_api import Error, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from playwright.sync_api import Browser, BrowserContext, Locator, Page

LIMIT = 90.0
#: seconds for the page to follow an action, and for a study to end, also on a slow machine
SHORT, LONG = 10.0, 400.0
#: seconds between two changes of the count, for the median and for the longest
REFRESH, LONGEST_REFRESH = (0.7, 1.6), 3.0
#: seconds after which an app that refuses a study would have started it
REFUSAL = 1.5
#: seconds a user takes between two actions
PAUSE = 0.3
#: seconds for a list to open: before, the text of a choice can be the value of the closed list
OPENING = 1.5
LOCAL = {"localhost", "127.0.0.1", "[::1]", "::1"}
#: the checks that `--only` selects
GROUPS = ["form", "study", "stop", "sessions"]
COUNT = re.compile(r"(\d+) / (\d+) points")
#: the titles that an app with tabs gives them
TABS = ("Form", "Study", "Results", "Points")
#: the control that a text labels, for a component that takes no accessible name: the one of its
#: `for`, else the first one after it in the nearest box that has one
LABELED = """text => {
    const controls = 'input, select, button, [role=combobox]';
    const target = text.closest('label')?.control;
    if (target) return target;
    for (let box = text.parentElement, up = 0; box && up < 3; box = box.parentElement, up++) {
        for (const control of box.querySelectorAll(controls)) {
            const place = text.compareDocumentPosition(control);
            const isAfter = place & Node.DOCUMENT_POSITION_FOLLOWING;
            if (isAfter && control.getClientRects().length) return control;
        }
    }
    return null;
}"""
IN_RESULTS = "element => Boolean(element.closest('table, svg, [role=grid]'))"
IN_HEADER = "element => Boolean(element.closest('header, [role=banner]'))"
CAPTION = re.compile(r"^\s*\S+ fins, gap \S+ mm, height \S+ mm\s*$")
UNDER = re.compile(r"At 90 °C or under: (\d+)")
BUTTONS = {
    "Ready": {"Run": True, "Stop": False, "Continue": False},
    "Running": {"Run": False, "Stop": True, "Continue": False},
    "Stopped": {"Run": True, "Stop": False, "Continue": True},
    "Finished": {"Run": True, "Stop": False, "Continue": False},
}
FIELDS = {"Fins": "fin_count", "Fin thickness (mm)": "fin_thickness"}


@dataclass
class Row:
    """A point: the inputs that vary, and its temperature or the model's error."""

    inputs: dict[str, float]
    highest: float | None = None
    error: str = ""


@dataclass
class Study:
    """What the page asks for a study, in its fields' texts, and the points expected."""

    first: tuple[str, str, str, str]
    second: tuple[str, str, str, str] | None = None
    #: the form's values that are not its first ones, by the model's field
    fixed: dict[str, float] = field(default_factory=dict)
    rows: list[Row] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        return [FIELDS[varied[0]] for varied in (self.first, self.second) if varied]

    def make_rows(self) -> None:
        axes = []
        for name, varied in zip(self.names, (self.first, self.second), strict=False):
            low, high, count = (float(text) for text in varied[1:])  # type: ignore[index]
            values = np.linspace(low, high, int(count))
            if name == "fin_count":
                values = np.unique(np.round(values))
            axes.append(values.tolist())
        points = itertools.product(*axes)
        self.rows = [Row(dict(zip(self.names, point, strict=True))) for point in points]


#: the study of the page's first values, a short one to stop, and one of a single input
WHOLE = Study(("Fins", "4", "40", "19"), ("Fin thickness (mm)", "0.5", "2", "16"))
SHORTER = Study(("Fins", "16", "28", "7"), ("Fin thickness (mm)", "0.5", "2.5", "21"))
SINGLE = Study(("Fins", "4", "40", "19"))
#: a short one of another heat sink, in copper: the form must reach the model
COPPER = Study(SHORTER.first, SHORTER.second, {"conductivity": 390.0, "power": 80.0})
STUDIES = [WHOLE, SHORTER, SINGLE, COPPER]


class CheckError(Exception):
    """What the app does and should not, for its report."""


def expect(condition: object, message: str) -> None:
    if not condition:
        raise CheckError(message)


def wait_until(condition: Callable[[], Any], message: Callable[[], str], timeout: float) -> Any:
    """Wait for `condition`, and give its value; `message` tells what the page shows instead."""
    end = time.monotonic() + timeout
    while True:
        if value := condition():
            return value
        if time.monotonic() > end:
            raise CheckError(message())
        time.sleep(0.05)


# --- The model ----------------------------------------------------------------------------------


def _solve(model: str, inputs: dict[str, float]) -> tuple[float | None, str]:
    """Compute a point, in a process of the pool."""
    thermal = sys.modules.get("thermal")
    if thermal is None:
        spec = importlib.util.spec_from_file_location("thermal", model)
        assert spec is not None
        assert spec.loader is not None
        thermal = importlib.util.module_from_spec(spec)
        sys.modules["thermal"] = thermal
        spec.loader.exec_module(thermal)
    try:
        sink = thermal.HeatSink(**inputs)
        return thermal.solve(sink, refinement=2).highest, ""
    except ValueError as error:
        return None, str(error)


def compute_expected(model: Path, studies: list[Study]) -> None:
    rows, sinks = [], []
    for study in studies:
        study.make_rows()
        rows += study.rows
        sinks += [{**study.fixed, **row.inputs} for row in study.rows]
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        models = itertools.repeat(str(model))
        found = pool.map(_solve, models, sinks, chunksize=4)
        for row, (highest, error) in zip(rows, found, strict=True):
            row.highest, row.error = highest, error


# --- The page -----------------------------------------------------------------------------------


class AppPage:
    """The page of an app, with what a user reads and does in it."""

    def __init__(self, context: BrowserContext, url: str) -> None:
        self.page: Page = context.new_page()
        self.page.set_default_timeout(SHORT * 1000)
        self._marks = 0
        self.outside: set[str] = set()
        self.errors: list[str] = []
        self.page.on("request", lambda request: self._note_address(request.url))
        self.page.on("websocket", lambda websocket: self._note_address(websocket.url))
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(url)
        self.wait_for_status("Ready", timeout=30)

    def _note_address(self, url: str) -> None:
        address = urlsplit(url)
        if address.scheme in {"http", "https", "ws", "wss"} and address.hostname not in LOCAL:
            self.outside.add(f"{address.scheme}://{address.hostname}")

    def _shown(self, locator: Locator) -> list[Locator]:
        return [match for match in locator.all() if match.is_visible()]

    def _tabs(self) -> list[Locator]:
        if tabs := self._shown(self.page.get_by_role("tab")):
            return tabs
        # tabs without a role, by their titles
        titles = [self._shown(self.page.get_by_text(title, exact=True)) for title in TABS]
        return [shown[0] for shown in titles if shown]

    def find(self, what: str, *finds: Callable[[], Locator | None]) -> Locator:
        """Get what the first of `finds` gives, in the tab shown, then in the others."""

        def look_for(find: Callable[[], Locator | None]) -> Locator | None:
            if found := find():
                return found
            for tab in self._tabs():
                if tab.get_attribute("aria-selected") != "true":
                    tab.click()
                    self.page.wait_for_timeout(PAUSE * 1000)
                    if found := find():
                        return found
            return None

        def look() -> Locator | None:
            return next((found for find in finds if (found := look_for(find))), None)

        found: Locator = wait_until(look, lambda: f"the page has no {what}", SHORT)
        return found

    def field(self, label: str) -> Locator:
        def find() -> Locator | None:
            matches = self._shown(self.page.get_by_label(label, exact=True))
            # by role too: a label around a `<select>` holds the text of its choices
            for role in ("spinbutton", "combobox", "textbox"):
                matches += self._shown(self.page.get_by_role(role, name=label, exact=True))
            for match in matches:
                role = (match.get_attribute("role") or "").lower()
                tag = str(match.evaluate("element => element.tagName")).lower()
                if tag in {"input", "select", "button"} or role in {"combobox", "spinbutton"}:
                    return match
            return None

        def find_by_text() -> Locator | None:
            for text in self._shown(self.page.get_by_text(label, exact=True)):
                control = text.evaluate_handle(LABELED).as_element()
                if control is not None:
                    self._marks += 1
                    mark = f"{self._marks}"
                    control.evaluate("(element, mark) => element.dataset.acceptance = mark", mark)
                    return self.page.locator(f'[data-acceptance="{mark}"]')
            return None

        return self.find(f'field whose accessible name is "{label}"', find, find_by_text)

    def fill(self, label: str, text: str) -> None:
        control = self.field(label)
        control.fill(text)
        control.press("Enter")
        self.page.wait_for_timeout(PAUSE * 1000)

    def choose(self, label: str, choice: str) -> None:
        control = self.field(label)
        if control.evaluate("element => element.tagName") == "SELECT":
            control.select_option(label=choice)
        else:
            try:
                control.click(timeout=2000)
            except Error:  # an input that the component draws over, which takes the keyboard
                control.focus()
                control.press("ArrowDown")
            self._option(label, choice).click()
        self.page.wait_for_timeout(PAUSE * 1000)

    def _option(self, label: str, choice: str) -> Locator:
        opened = time.monotonic()

        def find() -> Locator | None:
            if shown := self._shown(self.page.get_by_role("option", name=choice, exact=True)):
                return shown[-1]
            # A list that opens between two searches can hold a radio button inside its option,
            # which takes no click: look for the other roles once the list had time to open.
            if time.monotonic() - opened < OPENING:
                return None
            for role in ("menuitem", "radio"):
                if shown := self._shown(self.page.get_by_role(role, name=choice, exact=True)):
                    return shown[-1]
            # a list without roles: it opens over the page, at the end of the document
            shown = self._shown(self.page.get_by_text(choice, exact=True))
            shown = [one for one in shown if not one.evaluate(IN_RESULTS)]
            return shown[-1] if shown else None

        found: Locator = wait_until(
            find, lambda: f'the list "{label}" shows no choice "{choice}"', SHORT
        )
        return found

    def button(self, name: str) -> Locator:
        def find() -> Locator | None:
            for role in ("button", "link"):
                shown = self._shown(self.page.get_by_role(role, name=name, exact=True))
                if len(shown) > 1:  # the framework's own, such as Streamlit's "Stop" in its header
                    shown = [one for one in shown if not one.evaluate(IN_HEADER)]
                expect(len(shown) < 2, f'the page shows {len(shown)} buttons "{name}"')  # noqa: PLR2004 (two are ambiguous)
                if shown:
                    return shown[0]
            return None

        return self.find(f'button "{name}"', find)

    def click(self, name: str) -> None:
        button = self.button(name)
        wait_until(button.is_enabled, lambda: f'"{name}" is disabled', SHORT)
        button.click()

    def shows(self, text: str | re.Pattern[str]) -> bool:
        exact = isinstance(text, str)
        return bool(self._shown(self.page.get_by_text(text, exact=exact)))

    def wait_for_text(self, text: str | re.Pattern[str]) -> None:
        shown = text if isinstance(text, str) else text.pattern.replace("\\", "")
        wait_until(lambda: self.shows(text), lambda: f'the page does not show "{shown}"', SHORT)

    def find_text(self, text: str | re.Pattern[str]) -> None:
        """Wait for a text in the tab shown, or in another."""

        def find() -> Locator | None:
            matches = self.page.get_by_text(text, exact=isinstance(text, str))
            return next(iter(self._shown(matches)), None)

        self.find(f'text "{text if isinstance(text, str) else text.pattern}"', find)

    def status(self) -> str | None:
        for status in BUTTONS:
            if self.shows(f"Status: {status}"):
                return status
        return None

    def read_status(self) -> str:
        """Get the status, also when the page is replacing its text."""
        status: str = wait_until(self.status, lambda: "the page shows no status", SHORT)
        return status

    def read_count(self) -> tuple[int, int]:
        """Get the count of points, also when the page is replacing its text."""
        count: tuple[int, int] = wait_until(
            self.count, lambda: 'the page shows no count, such as "120 / 304 points"', SHORT
        )
        return count

    def wait_for_status(self, status: str, timeout: float = SHORT) -> None:
        text = f"Status: {status}"
        wait_until(
            lambda: self.shows(text),
            lambda: f'the page shows "Status: {self.status()}", not "{text}"',
            timeout,
        )

    def check_buttons(self, status: str) -> None:
        for name, enabled in BUTTONS[status].items():
            button = self.button(name)
            wait_until(
                lambda button=button, enabled=enabled: button.is_enabled() is enabled,  # type: ignore[misc]
                lambda name=name, enabled=enabled: (  # type: ignore[misc]
                    f'"{name}" is {"disabled" if enabled else "enabled"} in the status "{status}"'
                ),
                SHORT,
            )

    def count(self) -> tuple[int, int] | None:
        for match in self._shown(self.page.get_by_text(COUNT)):
            if found := COUNT.search(match.text_content() or ""):
                return int(found[1]), int(found[2])
        return None

    def drawing(self) -> Locator:
        name = "Heat sink section"

        def find() -> Locator | None:
            page = self.page
            places = [page.get_by_label(name, exact=True), page.get_by_alt_text(name, exact=True)]
            places += [page.get_by_role("img", name=name, exact=True)]
            return next((shown[0] for place in places if (shown := self._shown(place))), None)

        return self.find(f'drawing whose accessible name is "{name}"', find)

    def picture(self) -> bytes:
        """Get the drawing, without its caption, which can be in its box."""
        caption = self.page.get_by_text(CAPTION)
        return self.drawing().screenshot(mask=[caption], animations="disabled")

    def find_summary(self, rows: list[Row]) -> None:
        """Wait for the summary of the points `rows`."""
        done = [row.highest for row in rows if row.highest is not None]
        self.find_text(re.compile(rf"Coolest: {min(done):.1f} °C"))
        self.find_text(re.compile(rf"At 90 °C or under: {sum(t <= LIMIT for t in done)}\b"))
        self.find_text(re.compile(rf"Failed: {len(rows) - len(done)}\b"))

    def read_under(self) -> str | None:
        """Get the number of points under the limit, in the tab shown."""
        for match in self._shown(self.page.get_by_text(UNDER)):
            if found := UNDER.search(match.text_content() or ""):
                return found[1]
        return None

    def ask(self, study: Study) -> None:
        """Fill the fields of the study."""
        for prefix, varied in (("First", study.first), ("Second", study.second)):
            self.choose(f"{prefix} input", varied[0] if varied else "None")
            for name, text in zip(("from", "to", "values"), varied[1:] if varied else ()):
                self.fill(f"{prefix} {name}", text)

    def download(self, path: Path) -> list[dict[str, str]]:
        with self.page.expect_download() as download:
            self.click("Download CSV")
        download.value.save_as(path)
        with path.open(newline="", encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))

    def screenshot(self, folder: Path, name: str) -> None:
        """Save the page as it is, then each of its tabs."""
        self.page.screenshot(path=folder / f"{name}.png", full_page=True)
        tabs = self._tabs()
        for number, tab in enumerate(tabs if len(tabs) > 1 else [], 1):
            tab.click()
            self.page.wait_for_timeout(1000)
            self.page.screenshot(path=folder / f"{name}-tab-{number}.png", full_page=True)


def check_rows(study: Study, rows: list[dict[str, str]], computed: int | None = None) -> None:
    """Compare a CSV file with the model; only the first `computed` points are over."""
    header = ["point", *study.names, "highest", "state", "error"]
    expect(rows, "the CSV file has no row")
    expect(list(rows[0]) == header, f"the CSV header is {list(rows[0])}, not {header}")
    expect(len(rows) == len(study.rows), f"the CSV has {len(rows)} rows, not {len(study.rows)}")
    for number, (row, right) in enumerate(zip(rows, study.rows, strict=True), 1):
        place = f"row {number} of the CSV"
        expect(float(row["point"]) == number, f"{place} is point {row['point']}")
        for name, value in right.inputs.items():
            close = math.isclose(float(row[name]), value, abs_tol=1e-6)
            expect(close, f"{place}: {name} is {row[name]}, not {value:g}")
        is_over = computed is None or number <= computed
        state = "Waiting" if not is_over else "Failed" if right.highest is None else "Done"
        expect(row["state"] == state, f'{place}: the state is "{row["state"]}", not "{state}"')
        if state == "Done":
            assert right.highest is not None
            close = abs(float(row["highest"] or "nan") - right.highest) <= 0.001  # noqa: PLR2004 (from SPEC.md)
            expect(close, f"{place}: highest is {row['highest']}, not {right.highest:.4f}")
        else:
            expect(row["highest"] == "", f"{place}: highest is {row['highest']}, not empty")
        error = right.error if state == "Failed" else ""
        expect(row["error"] == error, f'{place}: the error is "{row["error"]}", not "{error}"')


# --- The checks ---------------------------------------------------------------------------------


@dataclass
class Report:
    """The result of each check, kept in order."""

    output: Path
    results: list[dict[str, str]] = field(default_factory=list)
    #: what each page asked outside of localhost, and its JavaScript errors
    outside: set[str] = field(default_factory=set)
    errors: list[str] = field(default_factory=list)

    def add(self, name: str, problem: str = "") -> None:
        self.results.append({"check": name, "problem": problem})
        line = f"FAIL  {name}: {problem}" if problem else f"pass  {name}"
        print(line, flush=True)  # noqa: T201 (the report)

    @contextlib.contextmanager
    def check(self, name: str, app: AppPage | None = None) -> Iterator[None]:
        """Note a failure, and let the next checks run."""
        try:
            yield
        except (CheckError, Error, ValueError, KeyError, TypeError) as error:
            self.add(name, str(error).split("\nCall log")[0].strip())
            if app is not None:
                with contextlib.suppress(Error):
                    file = re.sub(r"\W+", "-", name.lower())
                    app.page.screenshot(path=self.output / f"failed-{file}.png", full_page=True)
        else:
            self.add(name)


def check_drawing(app: AppPage, report: Report) -> None:
    first, second = "12 fins, gap 4 mm, height 30 mm", "20 fins, gap 2 mm, height 30 mm"
    with report.check("Drawing: the caption and the drawing follow the form", app):
        app.find_text(first)
        before = app.picture()
        app.fill("Fins", "20")
        app.wait_for_text(second)
        wait_until(lambda: app.picture() != before, lambda: "the drawing did not change", SHORT)
        app.fill("Fins", "12")
        app.wait_for_text(first)


def check_form(app: AppPage, report: Report) -> None:
    """Fill the form with wrong values: `Run` starts nothing."""
    fins, component = (
        "60 fins take 60 mm of the 60 mm base",
        "The component is wider than the base",
    )
    cases = [("Fins", "60", "12", fins), ("Component width (mm)", "70", "30", component)]
    for label, wrong, right, message in cases:
        with report.check(f'Form: "{message}"', app):
            app.fill(label, wrong)
            # a component can put a bullet or an icon around the message
            shown = re.compile(re.escape(message))
            app.wait_for_text(shown)
            app.click("Run")
            app.page.wait_for_timeout(REFUSAL * 1000)
            status = app.read_status()
            expect(status == "Ready", f'"Run" started a study: "{status}"')
            app.fill(label, right)
            wait_until(
                lambda shown=shown: not app.shows(shown),  # type: ignore[misc]
                lambda: "the message stays once the form is right",
                SHORT,
            )


def check_range(app: AppPage, report: Report) -> None:
    label = "Base depth (mm)"
    with report.check("Form: a value out of its range starts nothing", app):
        app.fill(label, "-5")
        if _number(app.field(label)) == -5:  # noqa: PLR2004 (else the field refused it)
            app.click("Run")
            app.page.wait_for_timeout(REFUSAL * 1000)
            status = app.read_status()
            expect(status == "Ready", f'"Run" started a study: "{status}"')


def check_ready(app: AppPage, report: Report) -> None:
    with report.check('Buttons: "Ready"', app):
        app.check_buttons("Ready")


def _follow(app: AppPage, total: int) -> list[float]:
    """Get the time of each change of the count, until the study is finished."""
    changes: list[float] = []
    last, end = app.count(), time.monotonic() + LONG
    while not app.shows("Status: Finished"):
        expect(time.monotonic() < end, f"the study is not finished after {LONG:g} s: {last}")
        now = app.count()
        if now is not None and now != last:  # None while the page replaces the text
            expect(now[1] == total, f"the count is {now}, for {total} points")
            changes.append(time.monotonic())
            last = now
    return changes


def check_whole_study(app: AppPage, report: Report) -> None:
    study, changes = WHOLE, []
    total = len(study.rows)
    with report.check('Whole study: from "Run" to "Finished"', app):
        app.click("Run")
        app.wait_for_status("Running")
        app.check_buttons("Running")
        with report.check("Page alive: the drawing follows the form while a study runs", app):
            # an input that does not vary: an app that reads it now gives other temperatures
            before = app.picture()
            app.fill("Fin height (mm)", "40")
            app.wait_for_text("12 fins, gap 4 mm, height 40 mm")
            wait_until(lambda: app.picture() != before, lambda: "the drawing did not change", SHORT)
            expect(app.read_status() == "Running", "the study was over: this proves nothing")
        with report.check("Page alive: the summary follows the study", app):
            app.find_text(UNDER)
            under = app.read_under()
            wait_until(
                lambda: app.read_under() not in {None, under},
                lambda: f'"At 90 °C or under" stays {under} while the study runs',
                30,
            )
            expect(app.read_status() == "Running", "the summary changed at the end only")
        changes = _follow(app, total)
        app.wait_for_text(f"{total} / {total} points")
        app.check_buttons("Finished")
    with report.check("Whole study: the results change once a second", app):
        expect(len(changes) > 3, f"the count changed {len(changes)} times")  # noqa: PLR2004 (to compare)
        times = [after - before for before, after in itertools.pairwise(changes[:-1])]
        middle, longest = statistics.median(times), max(times)
        right = REFRESH[0] <= middle <= REFRESH[1] and longest <= LONGEST_REFRESH
        expect(right, f"every {middle:.2f} s in the middle, {longest:.2f} s at most")
    with report.check("Whole study: the summary", app):
        app.find_summary(study.rows)
    with report.check("Whole study: the CSV file has the model's temperatures", app):
        check_rows(study, app.download(report.output / "whole.csv"))
    with contextlib.suppress(Error):
        app.screenshot(report.output, "whole-study")


def _number(control: Locator) -> float | None:
    try:
        return float(control.input_value())
    except ValueError:
        return None


def check_refusals(app: AppPage, report: Report) -> None:
    """Ask for studies that are not possible, after one that is finished."""
    fins, thickness = WHOLE.first, WHOLE.second
    assert thickness is not None
    cases = {
        "the same input twice": Study(fins, fins),
        "a from over its to": Study(("Fins", "40", "4", "19"), thickness),
        "a from out of its range": Study(fins, ("Fin thickness (mm)", "-1", "2", "16")),
        "one value": Study(("Fins", "4", "4.4", "5"), thickness),
        "more than 2,000 points": Study(("Fins", "4", "100", "90"), (*thickness[:3], "90")),
    }
    before = app.count()  # None fails below, where a check notes it
    for name, study in cases.items():
        with report.check(f"Refused study: {name}", app):
            app.ask(study)
            if name == "a from out of its range" and _number(app.field("Second from")) != -1:
                continue  # the field keeps the user from entering it, which is right too
            app.click("Run")
            app.page.wait_for_timeout(REFUSAL * 1000)
            status, count = app.read_status(), app.read_count()
            expect(status == "Finished", f'"Run" started a study: "{status}"')
            expect(count == before, f"the results shown changed: {count}, not {before}")


def check_stop(app: AppPage, report: Report) -> None:
    study, total, stopped = SHORTER, len(SHORTER.rows), 0
    with report.check('Stop: "Stopped" shows once nothing is computed', app):
        app.ask(study)
        app.click("Run")
        app.wait_for_status("Running")
        shown = wait_until(
            lambda: (count := app.count()) and count[1] == total and count[0] > 0 and count[0],
            lambda: f"no point of the study shows: {app.count()}",
            60,
        )
        app.click("Stop")
        app.wait_for_status("Stopped")
        # at once: a point that ends later was still computed after "Stopped"
        rows = app.download(report.output / "stopped.csv")
        stopped = sum(row["state"] != "Waiting" for row in rows)
        app.check_buttons("Stopped")
        expect(shown <= stopped < total, f"{stopped} points of {total} stay, {shown} were shown")
        check_rows(study, rows, stopped)
        app.page.wait_for_timeout(2000)
        check_rows(study, app.download(report.output / "stopped.csv"), stopped)
        now = app.read_count()
        expect(now == (stopped, total), f"the count goes on once stopped: {stopped}, then {now}")
        app.find_summary(study.rows[:stopped])
    if not stopped:
        return
    with report.check('Continue: the study ends with the inputs that it had at "Run"', app):
        app.fill("Power (W)", "80")
        app.click("Continue")
        wait_until(
            lambda: app.status() in {"Running", "Finished"},
            lambda: f'"Continue" starts nothing: "{app.status()}"',
            SHORT,
        )
        fewest, end = stopped, time.monotonic() + LONG
        while not app.shows("Status: Finished"):
            expect(time.monotonic() < end, f"the study is not finished after {LONG:g} s")
            fewest = min(fewest, app.read_count()[0])
            expect(app.status() != "Stopped", "the study stopped before its end")
        expect(fewest == stopped, f'"Continue" went back to {fewest} points from {stopped}')
        check_rows(study, app.download(report.output / "continued.csv"))


def check_two_sessions(
    browser: Browser, url: str, report: Report, open_page: Callable[[Browser, str], AppPage]
) -> None:
    first = open_page(browser, url)
    second: AppPage | None = None
    with report.check("Two sessions: another browser has its own form and study", first):
        first.fill("Fins", "20")
        first.choose("Material", "Copper")
        first.fill("Power (W)", "80")
        first.ask(COPPER)
        first.click("Run")
        first.wait_for_status("Running")
        second = open_page(browser, url)  # waits for "Ready"
        second.find_text("12 fins, gap 4 mm, height 30 mm")
        second.ask(SINGLE)
        second.click("Run")
        overlap = first.read_status()
        expect(overlap == "Running", "the first study was over: this proves nothing")
        for app, study in ((second, SINGLE), (first, COPPER)):
            app.wait_for_status("Finished", LONG)
            total = len(study.rows)
            app.wait_for_text(f"{total} / {total} points")
        check_rows(COPPER, first.download(report.output / "session.csv"))
    if second is not None:
        with report.check("One input: a study of 19 points", second):
            second.find_text(re.compile(r"Coolest: 55\.9 °C"))
            check_rows(SINGLE, second.download(report.output / "one-input.csv"))
        with contextlib.suppress(Error):
            second.screenshot(report.output, "one-input")


def check_app(url: str, report: Report, browser: Browser, only: list[str]) -> None:
    pages: list[AppPage] = []

    def open_page(browser: Browser, url: str) -> AppPage:
        context = browser.new_context(
            viewport={"width": 1440, "height": 900}, accept_downloads=True, locale="en-US"
        )
        pages.append(AppPage(context, url))
        return pages[-1]

    groups: dict[str, list[Callable[[AppPage, Report], None]]] = {
        "form": [check_ready, check_drawing, check_form, check_range],
        "study": [check_whole_study, check_refusals],
        "stop": [check_stop],
    }
    try:
        for name, group in groups.items():
            if name in only:
                app = open_page(browser, url)
                for check in group:
                    check(app, report)
                app.page.close()
        if "sessions" in only:
            check_two_sessions(browser, url, report, open_page)
    except (CheckError, Error) as error:  # a page that doesn't open
        report.add("Page: it opens", str(error).split("\nCall log")[0])
    for app in pages:
        report.outside |= app.outside
        report.errors += app.errors
    outside = ", ".join(sorted(report.outside))
    report.add("Network: only localhost", outside and f"the page asked for {outside}")


# --- The server ---------------------------------------------------------------------------------


@dataclass
class Server:
    """An app that answers, and the process of its `run.sh`, 0 when another program started it."""

    url: str
    pid: int = 0


@contextlib.contextmanager
def serve(folder: Path, output: Path) -> Iterator[Server]:
    """Start the app of `folder` with its `run.sh`, on a free port."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    url = f"http://localhost:{port}"
    with (output / "server.log").open("w") as log:
        process = subprocess.Popen(
            ["/bin/bash", "run.sh"],
            cwd=folder,
            env={**os.environ, "PORT": str(port)},
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            wait_until(
                lambda: process.poll() is not None or _answers(url),
                lambda: f"the server does not answer: see {output / 'server.log'}",
                60,
            )
            expect(process.poll() is None, f"run.sh ended: see {output / 'server.log'}")
            yield Server(url, process.pid)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=5):  # noqa: S310 (localhost)
            return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--url", help="The address of an app that runs.")
    where.add_argument("--app", type=Path, help="The folder of an app, with its run.sh.")
    parser.add_argument("--model", type=Path, default=Path(__file__).with_name("thermal.py"))
    parser.add_argument("--output", type=Path, default=Path("acceptance"))
    parser.add_argument("--only", nargs="+", choices=GROUPS, default=GROUPS, help="Fewer checks.")
    arguments = parser.parse_args()
    if not arguments.model.is_file():
        parser.error(f"{arguments.model} is not a file: give the path of thermal.py")
    arguments.output.mkdir(parents=True, exist_ok=True)
    needed = {"study": [WHOLE], "stop": [SHORTER], "sessions": [COPPER, SINGLE]}
    studies = [study for name in arguments.only for study in needed.get(name, [])]
    compute_expected(arguments.model.resolve(), [s for s in STUDIES if s in studies])
    report = Report(arguments.output)
    server = (
        contextlib.nullcontext(Server(arguments.url))
        if arguments.url
        else serve(arguments.app.resolve(), arguments.output.resolve())
    )
    try:
        with server as served, sync_playwright() as playwright:
            # no other host has an address: a page that needs one fails here as it does offline
            rules = "MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"
            browser = playwright.chromium.launch(args=[f"--host-resolver-rules={rules}"])
            check_app(served.url, report, browser, arguments.only)
            browser.close()
    except CheckError as error:
        report.add("Server: it starts", str(error))
    failed = [result for result in report.results if result["problem"]]
    content = {"results": report.results, "javascript_errors": report.errors}
    (arguments.output / "report.json").write_text(json.dumps(content, indent=2) + "\n")
    for problem in report.errors:
        print(f"note  JavaScript error: {problem}")  # noqa: T201 (the report)
    print(f"{len(report.results) - len(failed)} of {len(report.results)} checks pass")  # noqa: T201 (the report)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
