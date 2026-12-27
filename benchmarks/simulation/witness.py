# /// script
# requires-python = ">=3.12"
# dependencies = ["attrs", "numpy"]
# ///
"""A plain app that does what `SPEC.md` says, to check `acceptance.py` itself.

It is no framework's app: it is not measured, and the developers of the apps don't get it.
`--fault` breaks one rule of the text, which a check of `acceptance.py` must then find:

    PORT=8000 uv run witness.py --model ../../src/examples/heatsink/thermal.py --fault late-stop
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import itertools
import json
import multiprocessing
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np

FAULTS = (
    "caption", "still-drawing", "no-check", "message-stays", "disabled-run", "rough-csv",
    "failed-left-out", "late-stop", "lost-points", "continue-with-form", "continue-from-start",
    "shared-session", "fast-refresh", "slow-refresh", "outside", "unnamed-field", "run-anything",
    "stuck-page", "live-form", "default-form", "late-results", "no-range",
)  # fmt: skip
LABELS = {
    "width": ("Base width (mm)", 60), "depth": ("Base depth (mm)", 60),
    "base_thickness": ("Base thickness (mm)", 5), "fin_count": ("Fins", 12),
    "fin_thickness": ("Fin thickness (mm)", 1), "fin_height": ("Fin height (mm)", 30),
    "source_width": ("Component width (mm)", 30), "power": ("Power (W)", 60),
    "air_speed": ("Air speed (m/s)", 2), "air_temperature": ("Air temperature (°C)", 25),
}  # fmt: skip
VARIABLE = ("fin_count", "fin_thickness", "fin_height", "air_speed", "air_temperature", "power")
fault, model = "", ""
sessions: dict[str, Session] = {}


def load(path: str) -> Any:
    spec = importlib.util.spec_from_file_location("thermal", path)
    assert spec is not None
    assert spec.loader is not None
    sys.modules["thermal"] = thermal = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(thermal)
    return thermal


def compute(path: str, sinks: list[dict[str, float]], stop: Any, results: Any) -> None:
    """Compute the points, in a process of its own."""
    thermal = load(path)
    for sink in sinks:
        if stop.is_set():
            break
        try:
            results.put((thermal.solve(thermal.HeatSink(**sink), refinement=2).highest, ""))
        except ValueError as error:
            results.put((None, str(error)))
    results.put(None)


class Session:
    """The study of a page."""

    def __init__(self) -> None:
        self.status = "Ready"
        self.names: list[str] = []
        self.over: list[tuple[float | None, str]] = []
        self.sinks: list[dict[str, float]] = []
        self.stop: Any = None

    def plan(self, form: dict[str, float], varied: list[dict[str, Any]]) -> str:
        """Make the points of a new study, or say why not."""
        names, axes = [row["name"] for row in varied], []
        if fault not in {"no-check", "run-anything"} and (
            form["fin_count"] * form["fin_thickness"] >= form["width"]
            or form["source_width"] > form["width"]
        ):
            return "Correct the form first"
        if fault not in {"no-range", "run-anything"}:
            limits = {name: -273.15 if name == "air_temperature" else 0 for name in form}
            if not all(limits[name] < value <= 10_000 for name, value in form.items()):  # noqa: PLR2004
                return "Correct the form first"
        if fault == "default-form":
            form = {name: value for name, (_, value) in LABELS.items()}
        for row in varied:
            least = -273.15 if row["name"] == "air_temperature" else 0
            if fault != "run-anything" and not least < row["from"] < row["to"] <= 10_000:  # noqa: PLR2004
                return "Correct the ranges"
            values = np.linspace(row["from"], row["to"], int(row["values"]))
            if row["name"] == "fin_count":
                values = np.unique(np.round(values))
            axes.append(values.tolist())
        points = list(itertools.product(*axes))
        if fault != "run-anything" and (
            len(set(names)) < len(names) or min(map(len, axes)) < 2 or len(points) > 2000  # noqa: PLR2004
        ):
            return "Choose two inputs, with 2 values or more, and 2,000 points at most"
        self.names, self.over = names, []
        self.sinks = [{**form, **dict(zip(names, point, strict=True))} for point in points]
        return ""

    def start(self) -> None:
        self.status = "Running"
        spawn = multiprocessing.get_context("spawn")
        self.stop, results = spawn.Event(), spawn.Queue()
        left = self.sinks[len(self.over) :]
        spawn.Process(target=compute, args=(model, left, self.stop, results), daemon=True).start()
        threading.Thread(target=self.follow, args=(self.stop, results), daemon=True).start()

    def follow(self, stop: Any, results: Any) -> None:
        while (result := results.get()) is not None:
            self.over.append(result)
        if stop.is_set() and fault == "lost-points":
            del self.over[len(self.over) // 2 :]
        self.status = "Finished" if len(self.over) == len(self.sinks) else "Stopped"

    def follow_form(self, form: dict[str, float]) -> None:
        self.stop.set()
        while self.status == "Running":
            time.sleep(0.005)
        others = {name: value for name, value in form.items() if name not in self.names}
        self.sinks = [{**sink, **others} for sink in self.sinks]
        self.start()

    def rows(self) -> list[list[Any]]:
        rows = []
        for number, sink in enumerate(self.sinks, 1):
            is_over = number <= len(self.over)
            highest, error = self.over[number - 1] if is_over else (None, "")
            state = "Waiting" if not is_over else "Failed" if highest is None else "Done"
            if state == "Failed" and fault == "failed-left-out":
                continue
            if highest is not None and fault == "rough-csv":
                highest = round(highest, 1)
            inputs = [sink[name] for name in self.names]
            rows.append([number, *inputs, "" if highest is None else highest, state, error])
        return rows

    def state(self) -> dict[str, Any]:
        done = [(value, i) for i, (value, _) in enumerate(self.over) if value is not None]
        summary = []
        if done and not (fault == "late-results" and self.status == "Running"):
            best, index = min(done)
            inputs = ", ".join(f"{LABELS[n][0]} {self.sinks[index][n]:g}" for n in self.names)
            summary = [
                f"Coolest: {best:.1f} °C ({inputs})",
                f"At 90 °C or under: {sum(value <= 90 for value, _ in done)}",  # noqa: PLR2004
                f"Failed: {len(self.over) - len(done)}",
            ]
        return {
            "status": self.status, "over": len(self.over), "total": len(self.sinks),
            "summary": summary, "rows": self.rows(), "names": [LABELS[n][0] for n in self.names],
        }  # fmt: skip


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        """Keep quiet."""

    def answer(self, body: str, kind: str = "application/json", **headers: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body.encode())

    def session(self) -> Session:
        name = "" if fault == "shared-session" else self.path.split("?")[1]
        return sessions.setdefault(name, Session())

    def do_GET(self) -> None:
        if self.path == "/":
            labels = {name: label for name, (label, _) in LABELS.items()}
            settings = json.dumps({"fault": fault, "labels": labels, "variable": VARIABLE})
            self.answer(PAGE.replace("SETTINGS", settings).replace("FIELDS", fields()), "text/html")
        elif self.path.startswith("/state"):
            self.answer(json.dumps(self.session().state()))
        elif self.path.startswith("/csv"):
            session, file = self.session(), io.StringIO()
            writer = csv.writer(file)
            writer.writerow(["point", *session.names, "highest", "state", "error"])
            writer.writerows(session.rows())
            disposition = 'attachment; filename="points.csv"'
            self.answer(file.getvalue(), "text/csv", Content_Disposition=disposition)
        else:
            self.send_error(404)

    def do_POST(self) -> None:  # noqa: C901 (a branch per action and per fault)
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        session, refused = self.session(), ""
        if self.path.startswith("/run"):
            refused = session.plan(asked["form"], asked["varied"])
            if not refused:
                session.start()
        elif self.path.startswith("/continue"):
            if fault == "continue-with-form":
                for sink in session.sinks:
                    sink["power"] = asked["form"]["power"]
            if fault == "continue-from-start":
                session.over = []
            session.start()
        elif self.path.startswith("/live"):  # the rest of the study follows the form
            session.follow_form(asked["form"])
        elif self.path.startswith("/stop"):
            if fault == "late-stop":  # it says so, and goes on for 0.4 s
                session.status = "Stopped"
                threading.Timer(0.4, session.stop.set).start()
            else:
                session.stop.set()
                while session.status == "Running":
                    time.sleep(0.005)
        self.answer(json.dumps({"refused": refused, **session.state()}))


def fields() -> str:
    return "".join(
        f"<label>{'Number of fins' if fault == 'unnamed-field' and name == 'fin_count' else label}"
        f' <input type="number" step="any" id="{name}" value="{value}"></label>'
        for name, (label, value) in LABELS.items()
    )


# ruff: noqa: E501 (the page's script)
PAGE = """<!doctype html><meta charset="utf-8"><title>Heat sink study</title>
<style>body{font:14px sans-serif;margin:1rem} label{display:inline-block;margin:.2rem}
input{width:5rem} #box{max-height:20rem;overflow:auto} svg{display:block}</style>
<h1>Heat sink study</h1>
<label>Material <select id="conductivity"><option value="200">Aluminium<option value="390">Copper
<option value="50">Steel</select></label>FIELDS
<p id="message" role="alert"></p><p id="refused" role="alert"></p>
<div id="drawing" role="img" aria-label="Heat sink section"></div><p id="caption"></p>
<div id="study"></div>
<button id="run">Run</button> <button id="stop">Stop</button> <button id="continue">Continue</button>
<button id="csv">Download CSV</button>
<p id="status"></p><progress id="bar" value="0"></progress> <span id="count"></span>
<div id="summary"></div><svg id="chart" width="700" height="300"></svg>
<div id="box"><table id="table"></table></div>
<script>
const {fault, labels, variable} = SETTINGS;
const $ = (id) => document.getElementById(id), id = '?' + crypto.randomUUID();
const g = (value) => String(Number(value.toPrecision(6)));
const first = {First: ['fin_count', 4, 40, 19], Second: ['fin_thickness', 0.5, 2, 16]};
for (const [prefix, values] of Object.entries(first)) {
  const names = prefix === 'Second' ? ['', ...variable] : variable;
  const options = names.map((n) => `<option value="${n}">${labels[n] ?? 'None'}</option>`);
  $('study').innerHTML += `<div><label>${prefix} input <select id="${prefix}">${options.join('')}
    </select></label>` + ['from', 'to', 'values'].map((n, i) => `<label>${prefix} ${n}
    <input type="number" step="any" id="${prefix}-${n}" value="${values[i + 1]}"></label>`).join('');
}
$('First').value = 'fin_count'; $('Second').value = 'fin_thickness';
const form = () => Object.fromEntries(
  ['conductivity', ...Object.keys(labels)].map((n) => [n, Number($(n).value)]));
function draw() {
  const f = form(), fins = f.fin_count * f.fin_thickness;
  const message = fins >= f.width ? `${g(f.fin_count)} fins take ${g(fins)} mm of the ${g(f.width)} mm base`
    : f.source_width > f.width ? 'The component is wider than the base' : '';
  if (message || fault !== 'message-stays') $('message').textContent = message;
  if (fault === 'disabled-run') $('run').disabled = Boolean(message);
  if (message) return;
  const gap = f.width / f.fin_count - f.fin_thickness, scale = 400 / f.width;
  const bar = (x, y, w, h, color) => `<rect x="${x * scale}" y="${y * scale}" width="${w * scale}"
    height="${h * scale}" fill="${color}"/>`;
  let shapes = bar(0, f.fin_height, f.width, f.base_thickness, '#94a3b8')
    + bar((f.width - f.source_width) / 2, f.fin_height + f.base_thickness, f.source_width, 3, '#dc2626');
  for (let i = 0; i < f.fin_count; i++)
    shapes += bar((i + .5) * f.width / f.fin_count - f.fin_thickness / 2, 0, f.fin_thickness,
      f.fin_height, '#94a3b8');
  if (fault !== 'still-drawing' || !$('drawing').innerHTML)
    $('drawing').innerHTML = `<svg width="400" height="${(f.fin_height + f.base_thickness + 3) * scale}">
      ${shapes}</svg>`;
  $('caption').textContent = `${g(f.fin_count)} fins, gap ${g(gap + (fault === 'caption' ? 1 : 0))} mm, `
    + `height ${g(f.fin_height)} mm`;
}
function show(state) {
  const {status, over, total, rows, names} = state;
  $('status').textContent = `Status: ${status}`;
  $('run').disabled = status === 'Running'
    || (fault === 'disabled-run' && $('message').textContent !== ''); $('stop').disabled = status !== 'Running';
  $('continue').disabled = status !== 'Stopped';
  $('bar').max = total || 1; $('bar').value = over;
  $('count').textContent = `${over} / ${total} points`;
  $('summary').innerHTML = state.summary.map((text) => `<p>${text}</p>`).join('');
  $('table').innerHTML = '<tr>' + ['Point', ...names, 'Highest (°C)', 'State', 'Error'].map(
    (n) => `<th>${n}</th>`).join('') + rows.map((row) => '<tr>' + row.map(
    (cell) => `<td>${cell}</td>`).join('')).join('');
  $('chart').innerHTML = rows.filter((row) => row.at(-2) === 'Done').map((row) =>
    `<circle cx="${row[1] * 15}" cy="${300 - row.at(-3)}" r="2"/>`).join('');
}
async function post(path, body) {
  const answer = await fetch(path + id, {method: 'POST', body: JSON.stringify(body)});
  const state = await answer.json();
  $('refused').textContent = state.refused ?? '';
  if (!state.refused) show(state);
}
$('run').onclick = () => post('/run', {form: form(), varied: ['First', 'Second'].filter(
  (p) => $(p).value).map((p) => ({name: $(p).value, from: Number($(p + '-from').value),
  to: Number($(p + '-to').value), values: Number($(p + '-values').value)}))});
$('stop').onclick = () => post('/stop', {});
$('continue').onclick = () => post('/continue', {form: form()});
$('csv').onclick = () => { location.href = '/csv' + id; };
document.addEventListener('change', () => {
  $('refused').textContent = '';
  if (fault !== 'stuck-page' || $('stop').disabled) draw();
  if (fault === 'live-form' && !$('stop').disabled) post('/live', {form: form()});
});
const poll = async () => show(await (await fetch('/state' + id)).json());
setInterval(poll, {'fast-refresh': 200, 'slow-refresh': 4000}[fault] ?? 1000);
if (fault === 'outside') fetch('https://example.com/').catch(() => {});
draw(); poll();
</script>"""


def main() -> None:
    global fault, model
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=str(Path(__file__).with_name("thermal.py")))
    parser.add_argument("--fault", choices=FAULTS, default="")
    arguments = parser.parse_args()
    fault, model = arguments.fault, arguments.model
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
