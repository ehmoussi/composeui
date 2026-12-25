"""What a user finds and does in the page of an app, whatever its framework, for `acceptance.py`.

It comes from the tests of the study and of the meshes (`benchmarks/simulation/acceptance.py`,
`benchmarks/mesh/page.py`), where it works on seven frameworks.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from playwright.sync_api import Error

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from playwright.sync_api import BrowserContext, Locator, Page

#: seconds for the page to follow an action, also on a slow machine
SHORT = 10.0
#: seconds a user takes between two actions
PAUSE = 0.3
#: seconds for a list to open: before, the text of a choice can be the value of the closed list
OPENING = 1.5
LOCAL = {"localhost", "127.0.0.1", "[::1]", "::1"}
#: the control that a text labels, for a component that takes no accessible name: the one of its
#: `for`, else the first one after it in the nearest box that has one
LABELED = """(text, controls) => {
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
CONTROLS = "input, select, button, [role=combobox], [role=slider]"
IN_HEADER = "element => Boolean(element.closest('header, [role=banner]'))"
ON = """element => element.matches('input[type=checkbox]') ? element.checked
    : element.getAttribute('aria-checked') === 'true'"""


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
        self.page.goto(url, timeout=60_000)  # beside many pages that work, one opens slowly

    def _note_address(self, url: str) -> None:
        address = urlsplit(url)
        if address.scheme in {"http", "https", "ws", "wss"} and address.hostname not in LOCAL:
            self.outside.add(f"{address.scheme}://{address.hostname}")

    def shown(self, locator: Locator) -> list[Locator]:
        return [match for match in locator.all() if match.is_visible()]

    def pause(self, seconds: float = PAUSE) -> None:
        self.page.wait_for_timeout(seconds * 1000)

    def _labeled(self, label: str, controls: str) -> Locator | None:
        """Get the control that the text `label` is just before."""
        for text in self.shown(self.page.get_by_text(label, exact=True)):
            control = text.evaluate_handle(LABELED, controls).as_element()
            if control is not None:
                self._marks += 1
                mark = f"{self._marks}"
                control.evaluate("(element, mark) => element.dataset.acceptance = mark", mark)
                return self.page.locator(f'[data-acceptance="{mark}"]')
        return None

    def look_for_field(self, label: str) -> Locator | None:
        """Get a field: one for a number rather than the slider of the same name."""
        matches = []
        for role in ("spinbutton", "combobox", "textbox"):
            matches += self.shown(self.page.get_by_role(role, name=label, exact=True))
        # by role first: a label around a `<select>` holds the text of its choices
        matches += self.shown(self.page.get_by_label(label, exact=True))
        matches += self.page.get_by_role("slider", name=label, exact=True).all()
        for match in matches:
            role = (match.get_attribute("role") or "").lower()
            tag = str(match.evaluate("element => element.tagName")).lower()
            if tag in {"input", "select", "button"} or role in {"combobox", "spinbutton", "slider"}:
                return match
        return self._labeled(label, CONTROLS)

    def field(self, label: str) -> Locator:
        found: Locator = wait_until(
            lambda: self.look_for_field(label), lambda: f'the page has no field "{label}"', SHORT
        )
        return found

    def fill(
        self, label: str, value: float, pause: float = PAUSE, control: Locator | None = None
    ) -> None:
        """Give a number to a field, or move a slider to it with the keyboard."""
        control = control or self.field(label)
        slides = "element => element.type === 'range' || element.getAttribute('role') === 'slider'"
        if control.evaluate(slides):
            self._slide(label, control, value)
        else:
            control.fill(f"{value:g}")
            control.press("Enter")
        self.pause(pause)

    def _slide(self, label: str, control: Locator, value: float) -> None:
        read = "element => Number(element.getAttribute('aria-valuenow') ?? element.value)"
        control.focus()
        for _ in range(400):
            left = value - float(control.evaluate(read))
            if abs(left) < 1e-6:  # noqa: PLR2004 (there)
                return
            control.press("ArrowRight" if left > 0 else "ArrowLeft")
        message = f'the arrow keys do not bring the slider "{label}" to {value:g}'
        raise CheckError(message)

    def choose(self, label: str, choice: str, pause: float = PAUSE) -> float:
        """Choose, and give the time of the choice: this script can take seconds to open a list."""
        control = self.field(label)
        if control.evaluate("element => element.tagName") == "SELECT":
            chosen = time.time()
            control.select_option(label=choice)
        else:
            try:
                control.click(timeout=2000)
            except Error:  # an input that the component draws over, which takes the keyboard
                control.focus()
                control.press("ArrowDown")
            option = self._option(label, choice)
            option.click(trial=True)  # the list has stopped moving
            chosen = time.time()
            option.click()
        self.pause(pause)
        return chosen

    def _option(self, label: str, choice: str) -> Locator:
        opened = time.monotonic()

        def find() -> Locator | None:
            if shown := self.shown(self.page.get_by_role("option", name=choice, exact=True)):
                return shown[-1]
            # A list that opens between two searches can hold a radio button inside its option,
            # which takes no click: look for the other roles once the list had time to open.
            if time.monotonic() - opened < OPENING:
                return None
            for role in ("menuitem", "radio"):
                if shown := self.shown(self.page.get_by_role(role, name=choice, exact=True)):
                    return shown[-1]
            # a list without roles: it opens over the page, at the end of the document
            shown = self.shown(self.page.get_by_text(choice, exact=True))
            return shown[-1] if shown else None

        found: Locator = wait_until(
            find, lambda: f'the list "{label}" shows no choice "{choice}"', SHORT
        )
        return found

    def look_for_checkbox(self, label: str) -> Locator | None:
        """Get a checkbox or a switch, also when the component draws over it or hides it."""
        for role in ("checkbox", "switch"):
            if matches := self.page.get_by_role(role, name=label, exact=True).all():
                return matches[0]
        return self._labeled(label, "input[type=checkbox], [role=checkbox], [role=switch]")

    def check(self, label: str, *, on: bool) -> None:
        control = self.look_for_checkbox(label)
        if control is None:
            message = f'the page has no checkbox "{label}"'
            raise CheckError(message)
        if control.evaluate(ON) is not on:
            try:
                control.click(timeout=1500)
            except Error:  # hidden under what the component draws: its label takes the click
                self.shown(self.page.get_by_text(label, exact=True))[0].click()
        # found again: a page can draw the checkbox again after each change
        wait_until(
            lambda: (now := self.look_for_checkbox(label)) and now.evaluate(ON) is on,
            lambda: f'a click does not turn "{label}" {"on" if on else "off"}',
            SHORT,
        )
        self.pause()

    def look_for_button(self, name: str) -> Locator | None:
        for role in ("button", "link"):
            shown = self.shown(self.page.get_by_role(role, name=name, exact=True))
            if len(shown) > 1:  # the framework's own, in its header
                shown = [one for one in shown if not one.evaluate(IN_HEADER)]
            if shown:
                return shown[0]
        return None

    def click(self, name: str) -> None:
        button = self.look_for_button(name)
        if button is None:
            message = f'the page has no button "{name}"'
            raise CheckError(message)
        button.click()
        self.pause()

    def read(self, text: re.Pattern[str]) -> re.Match[str] | None:
        """Get the first text of the page that `text` matches."""
        for match in self.shown(self.page.get_by_text(text)):
            with contextlib.suppress(Error):  # the page is replacing it
                if found := text.search(match.text_content(timeout=500) or ""):
                    return found
        return None


@dataclass
class Report:
    """The result of each check, kept in order."""

    output: Path
    results: list[dict[str, str]] = field(default_factory=list)
    #: for each feature of the last table: "present", "absent", or "wrong"
    features: dict[str, str] = field(default_factory=dict)
    #: what each page asked outside of localhost, and its JavaScript errors
    outside: set[str] = field(default_factory=set)
    errors: list[str] = field(default_factory=list)

    def add(self, name: str, problem: str = "") -> None:
        self.results.append({"check": name, "problem": problem})
        self.say(f"FAIL  {name}: {problem}" if problem else f"pass  {name}")

    def say(self, line: str) -> None:
        print(line, flush=True)  # noqa: T201 (the report)

    @property
    def failed(self) -> int:
        return sum(bool(result["problem"]) for result in self.results)

    @contextlib.contextmanager
    def check(self, name: str, app: AppPage | None = None) -> Iterator[None]:
        """Note a failure, and let the next checks run."""
        try:
            yield
        except (CheckError, Error, ValueError, IndexError, TypeError) as error:
            self.add(name, str(error).split("\nCall log")[0].strip())
            if app is not None:
                with contextlib.suppress(Error):
                    file = re.sub(r"\W+", "-", name.lower())
                    app.page.screenshot(path=self.output / f"failed-{file}.png")
        else:
            self.add(name)

    def write(self) -> None:
        content = {
            "results": self.results,
            "features": self.features,
            "javascript_errors": self.errors,
        }
        (self.output / "report.json").write_text(json.dumps(content, indent=2) + "\n")


@dataclass
class Server:
    """An app that answers, and the process of its `run.sh`, 0 when another program started it."""

    url: str
    pid: int = 0


@contextlib.contextmanager
def serve(folder: Path, output: Path, data: Path, port: int = 0) -> Iterator[Server]:
    """Start the app of `folder` with its `run.sh`, on `port` or on a free one."""
    if not port:
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
    url = f"http://localhost:{port}"
    # a program that stops this script, such as `timeout`, must also stop the server
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    with (output / "server.log").open("a") as log:
        process = subprocess.Popen(
            ["/bin/bash", "run.sh"],
            cwd=folder,
            env={**os.environ, "PORT": str(port), "DATA": str(data)},
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            wait_until(
                lambda: process.poll() is not None or _answers(url),
                lambda: f"the server does not answer: see {output / 'server.log'}",
                120,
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
