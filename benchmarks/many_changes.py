"""Measure a click that changes many widgets on the web: its time, its CPU and its response.

Two apps, each with one button that changes N widgets at each click:

- **labels:** N labels, each given a new text;
- **form:** N / 5 rows of the frameworks benchmark (`twins/composeui_app.py`): a label, a text
  input, an int input, a checkbox and a button, each but the button given a new value.

The clicks go through Starlette's test client, in this process, to one warm session. The
server's work is the whole request: the event, the callback, and the fragments rendered.

    uv run python benchmarks/many_changes.py --output benchmarks/results/many-changes-<commit>.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, cast

from starlette.testclient import TestClient
from twins.composeui_app import Row

from composeui.core.view import (
    ButtonView,
    LabelView,
    MainView,
    VerticalView,
    child,
    define_view,
)
from composeui.webcore.webapplication import WebApplication

#: the test client's address: the server answers only localhost, IP addresses and its names
LOCAL_SERVER = "http://127.0.0.1"
#: clicks timed together, for the time of one
CLICKS = 20
#: rounds of clicks, for their median
ROUNDS = 15


def _main_view(name: str, fields: dict[str, Any], change: Any) -> type[MainView]:
    namespace: dict[str, Any] = {field: child(cls) for field, cls in fields.items()}
    namespace["change"] = child(ButtonView, text="Change")
    namespace["__annotations__"] = {**fields, "change": ButtonView}

    def __attrs_post_init__(self: Any) -> None:  # noqa: N807 (a view's own hook)
        MainView.__attrs_post_init__(self)
        self.change.clicked.connect(lambda: change(self))

    namespace["__attrs_post_init__"] = __attrs_post_init__
    main_view = cast("type[MainView]", define_view(type(name, (MainView,), namespace)))
    main_view.app_title = name
    return main_view


def labels_app(count: int) -> type[MainView]:
    """Get a main view whose click gives each of `count` labels a new text."""
    clicks = [0]

    def change(view: Any) -> None:
        clicks[0] += 1
        for number in range(count):
            getattr(view, f"l{number}").text = f"Value <{number}> & {clicks[0]}"

    return _main_view(
        f"Labels{count}", {f"l{number}": LabelView for number in range(count)}, change
    )


def form_app(count: int) -> type[MainView]:
    """Get a main view whose click changes `count` widgets: `count` / 5 rows of fields."""
    clicks = [0]
    rows = count // 5

    def change(view: Any) -> None:
        clicks[0] += 1
        for number in range(rows):
            row = getattr(view, f"r{number}")
            row.label.text = f"Row <{number}> & {clicks[0]}"
            row.name.text = f"Name {clicks[0]}"
            row.count.value = clicks[0]
            row.flag.is_checked = not row.flag.is_checked

    body = define_view(
        type(
            f"Rows{count}",
            (VerticalView,),
            {
                "__annotations__": {f"r{number}": Row for number in range(rows)},
                **{f"r{number}": child(Row, index=number) for number in range(rows)},
            },
        )
    )
    return _main_view(f"Form{count}", {"body": body}, lambda view: change(view.body))


def measure(main_view: type[MainView]) -> dict[str, float]:
    """Time the clicks on `main_view`'s button: the wall time and the CPU time of one."""
    built: list[Any] = []

    class App(WebApplication[MainView]):
        def setup_session(self, view: MainView) -> None:
            built.append(view)

    starlette = App(build_main_view=main_view).create_starlette_app()
    with TestClient(
        starlette, base_url=LOCAL_SERVER, headers={"Sec-Fetch-Site": "same-origin"}
    ) as client:
        client.get("/")
        address = f"/_composeui/widget/{built[-1].change.renderer.widget_id}"
        for _ in range(CLICKS):  # warm up
            response = client.post(address, data={"event": "click"})
        walls, cpus = [], []
        for _ in range(ROUNDS):
            wall, cpu = time.perf_counter(), time.process_time()
            for _ in range(CLICKS):
                response = client.post(address, data={"event": "click"})
            walls.append((time.perf_counter() - wall) / CLICKS)
            cpus.append((time.process_time() - cpu) / CLICKS)
        response.raise_for_status()
    return {
        "click_ms": statistics.median(walls) * 1000,
        "cpu_ms": statistics.median(cpus) * 1000,
        "response_kib": len(response.content) / 1024,
        "fragments": response.text.count('hx-swap-oob="true"'),
    }


def _environment() -> dict[str, Any]:
    import composeui  # noqa: PLC0415

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],  # noqa: S607 (git from PATH)
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return {
        "composeui": getattr(composeui, "__version__", None),
        "commit": commit,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "cpus": os.cpu_count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--widgets", nargs="*", type=int, default=[100, 400])
    parser.add_argument("--output", type=Path, help="Where to write the JSON results.")
    arguments = parser.parse_args()
    results: dict[str, Any] = {"environment": _environment(), "labels": {}, "form": {}}
    for count in arguments.widgets:
        print(f"{count} widgets", file=sys.stderr)  # noqa: T201
        results["labels"][count] = measure(labels_app(count))
        results["form"][count] = measure(form_app(count))
    text = json.dumps(results, indent=2)
    if arguments.output is not None:
        arguments.output.write_text(text + "\n")
    print(text)  # noqa: T201


if __name__ == "__main__":
    main()
