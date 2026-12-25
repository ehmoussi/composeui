# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""A plain app that does what `SPEC.md` says, to check `acceptance.py` itself.

It is no framework's app: it is not measured, and the developers of the apps don't get it. Its page
is one script without a library. `--fault` breaks one rule of the text, which a check of
`acceptance.py` must then find:

    PORT=8000 DATA=/tmp/decisions uv run witness.py --fault lost-keys
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import numpy as np
from campaign import INPUTS, RESULTS, SIZES, TIMES, Campaign, load

#: each fault, and the words of the check that must find it
FAULTS = {
    "no-chart": "First page",
    "wrong-title": "First page",
    "bounds-excluded": "Filters",
    "failed-shown": "Filters",
    "late-filters": "Filters",
    "dead-reset": "Filters",
    "still-charts": "Filters",
    "still-table": "Filters",
    "moved-marks": "Marks",
    "stretched-axes": "Marks",
    "no-selection": "Selection",
    "selection-of-runs": "Selection",
    "sticky-selection": "Selection",
    "wrong-pointed": "Pointed run",
    "one-chart": "Pointed run",
    "dead-curve": "Pointed run",
    "sticky-pointer": "Pointed run",
    "hidden-current": "Current run",
    "unsorted": "Sort",
    "failed-first": "Sort",
    "wrong-cell": "Sort",
    "lost-keys": "Keyboard",
    "local-decisions": "Keyboard",
    "short-undo": "Undo",
    "no-redo": "Undo",
    "undo-over": "Undo",
    "silent-undo": "Undo",
    "no-team": "Team",
    "team-moves-table": "Team",
    "team-not-in-charts": "Team",
    "in-memory": "Restart",
    "small-only": "Large campaign",
    "wrong-link": "Copy link",
    "wrong-csv": "Download CSV",
    "outside": "Network",
}
fault = ""
lock = threading.Lock()
FILTERS = [
    ("Final temperature (°C)", 25, 180, 1),
    ("Mass (g)", 0, 500, 5),
    ("Pressure drop (Pa)", 0, 400, 5),
    ("Cost (€)", 0, 20, 0.5),
    ("Fins", 4, 30, 1),
    ("Air speed (m/s)", 0.5, 8, 0.1),
]

PAGE = r"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>TITLE</title>
<style>
body { font: 12px sans-serif; margin: 8px; display: grid; gap: 8px;
  grid-template-columns: 250px 570px 570px }
section { display: grid; gap: 4px; align-content: start }
.slider { position: relative; height: 18px; width: 220px; background: #eee }
.slider i { position: absolute; top: 2px; width: 14px; height: 14px; background: #246;
  border-radius: 7px; margin-left: -7px }
figure { margin: 0 } figcaption { font-weight: bold }
#runs { height: 290px; overflow-y: auto; position: relative; outline-offset: -2px }
#runs [role=row] { display: grid; grid-template-columns: 50px repeat(10, 1fr) 70px; height: 22px;
  align-items: center }
#runs [role=columnheader] { overflow: hidden; white-space: nowrap; cursor: pointer }
#runs #head { position: sticky; top: 0; background: #fff; z-index: 1 }
#runs .row { position: absolute; left: 0; right: 0 } .current { background: #fd9 }
canvas { border: 1px solid #ccc }
</style>
<section><h1 style="font-size: 16px; margin: 0">Campaign explorer</h1>
<label>Campaign <select id="size">SIZES</select></label>
<div id="filters"></div>
<button id="reset">Reset filters</button>
<div id="count"></div><div id="pointed"></div><div id="current"></div><div id="decisions"></div>
<div><button id="keep">Keep</button> <button id="reject">Reject</button>
<button id="clear">Clear</button> <button id="undo">Undo</button> <button id="redo">Redo</button>
</div><div id="message"></div><div id="offline"></div>
<div><button id="link">Copy link</button> <button id="csv">Download CSV</button></div></section>
<section id="left"></section><section id="right"></section>
<section style="grid-column: 1 / 4"><b>Runs</b>
<div id="runs" role="table" aria-label="Runs" tabindex="0"><div id="head" role="row"></div>
<div id="body"></div></div></section>
<script>
const FAULT = "FAULT", FILTERS = FILTER_LIST, COLUMNS = COLUMN_LIST, TIMES = TIME_LIST;
const $ = id => document.getElementById(id), me = Math.random().toString(36).slice(2);
const T = "Final temperature (°C)", M = "Mass (g)", P = "Pressure drop (Pa)", C = "Cost (€)";
const DECIMALS = DECIMAL_LIST, ROW = 22;
let size, runs, count = 0, shown = [], order = [], sort = ["Run", 1], ranges = {}, boxes = {};
let pointed = 0, current = 0, decisions = {}, steps = [], undone = [], sending = Promise.resolve();
let waiting = 0, curves = {}, busy = 0, dragged = null, held = false;

// --- the filters
for (const [name, low, high, step] of FILTERS) {
  const box = document.createElement("div"), slider = document.createElement("div");
  box.innerHTML = "<span></span> <output></output>";
  box.firstChild.textContent = name;
  slider.className = "slider";
  for (const side of [0, 1]) {
    const handle = document.createElement("i");
    handle.tabIndex = 0;
    handle.setAttribute("role", "slider");
    handle.setAttribute("aria-label", name + (side ? ", highest" : ", lowest"));
    handle.onkeydown = event => {
      const way = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
      if (way) { event.preventDefault(); setRange(name, side, ranges[name][side] + way * step); }
    };
    handle.onpointerdown = event => {
      handle.setPointerCapture(event.pointerId); held = true;
      handle.onpointermove = move => {
        const place = slider.getBoundingClientRect();
        const value = low + (move.clientX - place.left) / place.width * (high - low);
        setRange(name, side, low + Math.round((value - low) / step) * step);
      };
      handle.onpointerup = () => { handle.onpointermove = null; held = false; update(); };
    };
    slider.append(handle);
  }
  box.append(slider); $("filters").append(box);
}
const spec = name => FILTERS.find(one => one[0] === name);
function setRange(name, side, value) {
  const [, low, high] = spec(name), range = ranges[name];
  value = Math.round(value * 10) / 10;
  range[side] = side ? Math.min(high, Math.max(range[0], value))
    : Math.max(low, Math.min(range[1], value));
  drawSlider(name);
  if (!(FAULT === "late-filters" && held)) update();
}
function drawSlider(name) {
  const [, low, high] = spec(name), box = $("filters").children[FILTERS.indexOf(spec(name))];
  const handles = box.querySelectorAll("i");
  ranges[name].forEach((value, side) => {
    handles[side].style.left = (value - low) / (high - low) * 100 + "%";
    handles[side].setAttribute("aria-valuenow", value);
  });
  box.querySelector("output").textContent = ranges[name].join(" to ");
}
function reset() {
  for (const [name, low, high] of FILTERS) { ranges[name] = [low, high]; drawSlider(name); }
  boxes = {};
}
$("reset").onclick = () => { if (FAULT !== "dead-reset") { reset(); update(); } };

function isShown(run) {
  for (const [name, low, high] of FILTERS) {
    const [from, to] = ranges[name], value = runs[name][run - 1];
    if (from === low && to === high) continue;
    if (value === null) { if (FAULT === "failed-shown") continue; return false; }
    if (FAULT === "bounds-excluded" ? value <= from || value >= to : value < from || value > to)
      return false;
  }
  for (const [title, box] of Object.entries(boxes)) {
    if (box.only) { if (!box.only.has(run)) return false; continue; }
    const { x, y } = charts[title];
    const [a, b] = [runs[x][run - 1], runs[y][run - 1]];
    if (a === null || a < box.x[0] || a > box.x[1] || b < box.y[0] || b > box.y[1]) return false;
  }
  return true;
}
function update() {
  shown = [];
  for (let run = 1; run <= count; run++) if (isShown(run)) shown.push(run);
  if (current && FAULT !== "hidden-current" && !isShown(current)) current = 0;
  sortRows(); draw();
}

// --- the charts
const charts = {
  "Mass and temperature": { x: M, y: T, side: "left" },
  "Pressure and cost": { x: P, y: C, side: "right" },
  "Fin heights": { x: "Fin height (mm)", bars: 25, from: 10, to: 60, side: "left" },
  "Powers": { x: "Power (W)", bars: 20, from: 20, to: 120, side: "right" },
  "Warm-up": { x: "Time (s)", side: "right" },
};
if (FAULT === "no-chart") delete charts["Powers"];
const L = 46, B = 30, TOP = 8, R = 10;
for (const [title, chart] of Object.entries(charts)) {
  const box = document.createElement("figure"), canvas = document.createElement("canvas");
  box.setAttribute("aria-label", title);
  box.innerHTML = "<figcaption></figcaption>";
  box.firstChild.textContent = title;
  canvas.width = 560; canvas.height = chart.y ? 260 : 86;
  chart.canvas = canvas; chart.pen = canvas.getContext("2d");
  box.append(canvas); $(chart.side).append(box);
  if (chart.y) listen(title, chart);
}
const place = (value, from, to, low, high) => low + (value - from) / (to - from) * (high - low);
function axes(chart) {
  let [, x0, x1] = spec(chart.x), [, y0, y1] = spec(chart.y);
  if (FAULT === "stretched-axes" && shown.length)
    x1 = Math.max(...shown.map(run => runs[chart.x][run - 1] || 0)) || x1;
  const { width, height } = chart.canvas;
  return {
    at: run => [place(runs[chart.x][run - 1], x0, x1, L, width - R),
      place(runs[chart.y][run - 1], y0, y1, height - B, TOP)],
    back: (x, y) => [place(x, L, width - R, x0, x1), place(y, height - B, TOP, y0, y1)],
  };
}
function frame(chart, xTitle, yTitle) {
  const { pen, canvas: { width, height } } = chart;
  pen.fillStyle = "#fff"; pen.fillRect(0, 0, width, height);
  pen.strokeStyle = "#888"; pen.strokeRect(L, TOP, width - R - L, height - B - TOP);
  pen.fillStyle = "#000"; pen.fillText(xTitle, width / 2, height - 4);
  pen.save(); pen.translate(10, height / 2 + 30); pen.rotate(-Math.PI / 2);
  pen.fillText(yTitle, 0, 0); pen.restore();
}
function drawPoints(title) {
  const chart = charts[title], { pen } = chart, { at } = axes(chart), inside = new Set(shown);
  frame(chart, chart.x, chart.y);
  const mark = (run, color, half) => {
    if (runs[T][run - 1] === null) return;
    let [x, y] = at(run);
    if (FAULT === "moved-marks") x += run % 2 ? 9 : 0;
    pen.fillStyle = color; pen.fillRect(x - half, y - half, 2 * half, 2 * half);
  };
  for (let run = 1; run <= count; run++) if (!inside.has(run)) mark(run, "#ddd", 1.5);
  for (const run of shown) mark(run, "#47a", 1.5);
  for (const run of shown) if (decisions[run]) {
    if (FAULT === "team-not-in-charts" && decisions[run].by !== me) continue;
    const made = decisions[run].decision;
    if (made) mark(run, made === "Kept" ? "#2a2" : "#d22", 3);
  }
  if (current) mark(current, "#f90", 7);
  const isLeft = FAULT === "one-chart" && title === "Pressure and cost";
  if (pointed && !isLeft) mark(pointed, "#e0e", 7);
  pen.fillStyle = "#2a2"; pen.fillText("Kept", 480, 20);
  pen.fillStyle = "#d22"; pen.fillText("Rejected", 480, 34);
  const box = dragged?.title === title ? dragged : boxes[title];
  if (box) {
    const [a, b, c, d] = box.pixels; pen.strokeStyle = "#000";
    pen.strokeRect(Math.min(a, c), Math.min(b, d), Math.abs(a - c), Math.abs(b - d));
  }
}
function drawBars(title) {
  const chart = charts[title], { pen, bars, from, to } = chart, heights = Array(bars).fill(0);
  frame(chart, chart.x, "Runs");
  for (const run of shown)
  {
    const bar = (runs[chart.x][run - 1] - from) / (to - from) * bars;
    heights[Math.min(bars - 1, Math.floor(bar + 1e-9))]++;
  }
  const most = Math.max(...heights, 1), { width, height } = chart.canvas;
  pen.fillStyle = "#47a";
  heights.forEach((one, bar) => {
    const wide = (width - R - L) / bars, tall = one / most * (height - B - TOP);
    pen.fillRect(L + bar * wide + 1, height - B - tall, wide - 2, tall);
  });
}
function drawCurves() {
  const chart = charts["Warm-up"], { pen, canvas: { width, height } } = chart;
  frame(chart, "Time (s)", "Temperature (°C)");
  const lines = [[current, "#f90"], [FAULT === "dead-curve" ? 0 : pointed, "#e0e"]]
    .filter(([run]) => curves[run]);
  const most = Math.max(...lines.flatMap(([run]) => curves[run]), 30);
  for (const [run, color] of lines) {
    pen.strokeStyle = color; pen.beginPath();
    curves[run].forEach((value, index) => pen.lineTo(
      place(TIMES[index], 0, 1800, L, width - R), place(value, 25, most, height - B, TOP)));
    pen.stroke();
  }
}
async function fetchCurve(run) {
  if (!run || curves[run]) return;
  const asked = size, curve = await (await fetch(`curve?size=${size}&run=${run}`)).json();
  if (asked === size) { curves[run] = curve; drawCurves(); }
}
function draw() {
  if (!(FAULT === "still-charts" && shown.length !== count)) {
    drawPoints("Mass and temperature"); drawPoints("Pressure and cost");
    drawBars("Fin heights"); if (charts["Powers"]) drawBars("Powers");
  }
  drawCurves(); drawRows();
  $("count").textContent = `${shown.length} of ${count} runs`;
  $("pointed").textContent = "Pointed: " + (pointed ? `run ${pointed}` : "none");
  $("current").textContent = "Current: " + (current ? `run ${current}` : "none");
  const all = Object.values(decisions).map(one => one.decision);
  $("decisions").textContent = `Kept: ${all.filter(one => one === "Kept").length}, ` +
    `rejected: ${all.filter(one => one === "Rejected").length}`;
  $("undo").disabled = !steps.length; $("redo").disabled = !undone.length;
}
function listen(title, chart) {
  const { canvas } = chart;
  let start = null;
  const where = event => {
    const box = canvas.getBoundingClientRect();
    return [event.clientX - box.left - 1, event.clientY - box.top - 1];
  };
  canvas.onpointerdown = event => {
    start = where(event); canvas.setPointerCapture(event.pointerId);
  };
  canvas.onpointermove = event => {
    const [x, y] = where(event);
    if (start) { dragged = { title, pixels: [...start, x, y] }; drawPoints(title); return; }
    const { at } = axes(chart);
    let best = 0, least = 10;
    for (const run of shown) {
      if (runs[T][run - 1] === null) continue;
      const [a, b] = at(run), far = Math.hypot(a - x, b - y);
      if (far < least) { least = far; best = run; }
    }
    if (best && FAULT === "wrong-pointed") best = best % count + 1;
    if (!best && FAULT === "sticky-pointer") return;
    if (best !== pointed) { pointed = best; draw(); fetchCurve(best); }
  };
  canvas.onpointerleave = () => {
    if (pointed && FAULT !== "sticky-pointer") { pointed = 0; draw(); }
  };
  canvas.onpointerup = event => {
    const [x, y] = where(event), [a, b] = start || [x, y], { back } = axes(chart);
    start = dragged = null;
    if (Math.hypot(a - x, b - y) < 4) { if (FAULT !== "sticky-selection") delete boxes[title]; }
    else if (FAULT !== "no-selection") {
      const [one, two] = [back(a, b), back(x, y)], ascending = (p, q) => p - q;
      delete boxes[title];
      const box = { x: [one[0], two[0]].sort(ascending), y: [one[1], two[1]].sort(ascending),
        pixels: [a, b, x, y] };
      boxes[title] = box;
      if (FAULT === "selection-of-runs") { update(); box.only = new Set(shown); }
    }
    update();
  };
}

// --- the table
const cell = (name, run) => name === "Run" ? run : name === "Decision" ?
  decisions[run]?.decision || "" : runs[name][run - 1];
function sortRows() {
  const [name, way] = sort;
  order = [...shown];
  if (name === "Run" && way === 1 || FAULT === "unsorted") return;
  order.sort((one, two) => {
    const [a, b] = [cell(name, one), cell(name, two)];
    if (a === null || b === null) return ((a === null) - (b === null)) *
      (FAULT === "failed-first" ? -1 : 1) || one - two;
    return (a < b ? -way : a > b ? way : 0) || one - two;
  });
}
const HEAD = ["Run", ...COLUMNS, "Decision"];
for (const name of HEAD) {
  const head = document.createElement("span");
  head.setAttribute("role", "columnheader"); head.textContent = name;
  head.onclick = () => { sort = [name, sort[0] === name ? -sort[1] : 1]; sortRows(); draw(); };
  $("head").append(head);
}
function drawRows() {
  if (FAULT === "still-table" && $("body").children.length && shown.length !== count) return;
  const table = $("runs"), body = $("body"), first = Math.floor(table.scrollTop / ROW);
  body.style.height = order.length * ROW + "px";
  body.replaceChildren(...order.slice(first, first + 14).map((run, index) => {
    const row = document.createElement("div");
    row.className = "row" + (run === current ? " current" : "");
    row.setAttribute("role", "row"); row.dataset.run = run;
    if (run === current) row.setAttribute("aria-selected", "true");
    row.style.top = (first + index + 1) * ROW + "px";
    for (const name of HEAD) {
      const value = cell(name, run), one = document.createElement("span");
      one.setAttribute("role", "cell");
      one.textContent = value === null ? "" : name in DECIMALS ?
        (value + (FAULT === "wrong-cell" && name === M ? 1 : 0)).toFixed(DECIMALS[name]) : value;
      row.append(one);
    }
    return row;
  }));
}
$("runs").onscroll = drawRows;
$("runs").onclick = event => {
  const row = event.target.closest(".row");
  if (row) go(Number(row.dataset.run));
};
function go(run) {
  current = run;
  const table = $("runs"), top = order.indexOf(run) * ROW;
  if (top < table.scrollTop) table.scrollTop = top;
  if (top > table.scrollTop + table.clientHeight - 2 * ROW)
    table.scrollTop = top - table.clientHeight + 2 * ROW;
  draw(); fetchCurve(run);
}
let last = 0;
$("runs").onkeydown = event => {
  const way = { ArrowDown: 1, ArrowUp: -1 }[event.key], at = order.indexOf(current);
  const choice = { k: "Kept", r: "Rejected", u: "" }[event.key.toLowerCase()];
  if (event.ctrlKey || (way === undefined && choice === undefined)) return;
  event.preventDefault();
  if (FAULT === "lost-keys" && performance.now() - last < 60) return;
  last = performance.now();
  if (way && current && order[at + way]) go(order[at + way]);
  if (choice !== undefined) decide(choice);
};

// --- the decisions
const warn = () => { $("offline").textContent = "Connection lost"; };
function post(run, decision, undo) {
  if (FAULT === "local-decisions") return Promise.resolve(true);
  waiting++;
  const asked = { size, run, decision, by: me, undo: Boolean(undo) };
  const answer = sending.then(async () => {
    const late = setTimeout(warn, 2500);
    const answered = await fetch("decide", { method: "POST", body: JSON.stringify(asked) });
    clearTimeout(late); $("offline").textContent = "";
    return (await answered.json()).done;
  });
  sending = answer.finally(() => { waiting--; }).catch(() => {});
  return answer;
}
function decide(decision) {
  const before = decisions[current]?.decision || "";
  if (!current || before === decision) return;
  steps.push({ run: current, before, after: decision });
  if (FAULT === "short-undo") steps = steps.slice(-5);
  undone = [];
  decisions[current] = { decision, by: me };
  post(current, decision); draw();
}
function back(from, to, key, other) {
  const step = from.pop();
  if (!step) return;
  const now = decisions[step.run];
  $("message").textContent = "";
  if (now && now.by !== me && FAULT !== "undo-over") {
    if (FAULT !== "silent-undo")
      $("message").textContent = `Undo: run ${step.run} was changed by someone else`;
  } else {
    to.push(step);
    decisions[step.run] = { decision: step[key], by: me };
    post(step.run, step[key], FAULT !== "undo-over").then(done => { if (!done) {
      to.splice(to.indexOf(step), 1);
      $("message").textContent = `Undo: run ${step.run} was changed by someone else`;
    } });
  }
  draw();
}
$("undo").onclick = () => back(steps, undone, "before");
$("redo").onclick = () => { if (FAULT !== "no-redo") back(undone, steps, "after"); };
$("keep").onclick = () => decide("Kept");
$("reject").onclick = () => decide("Rejected");
$("clear").onclick = () => decide("");
document.addEventListener("keydown", event => {
  if (event.ctrlKey && event.key.toLowerCase() === "z") {
    event.preventDefault(); $(event.shiftKey ? "redo" : "undo").click();
  }
});
async function follow() {
  if (!busy && !waiting && FAULT !== "no-team") {
    const asked = size, late = setTimeout(warn, 2500);
    busy++;
    try {
      const now = await (await fetch(`decisions?size=${size}`)).json();
      $("offline").textContent = "";
      if (asked === size && !waiting && JSON.stringify(now) !== JSON.stringify(decisions)
        && FAULT !== "local-decisions") {
        decisions = now;
        if (FAULT === "team-moves-table") $("runs").scrollTop = 0;
        draw();
      }
    } catch { $("offline").textContent = "Connection lost"; }
    clearTimeout(late); busy--;
  }
  setTimeout(follow, 1000);
}

// --- the campaign
async function open(name) {
  const [all, made] = await Promise.all(
    [fetch(`runs?size=${name}`), fetch(`decisions?size=${name}`)]);
  runs = await all.json(); decisions = await made.json(); size = name;
  count = runs[M].length; current = pointed = 0; steps = []; undone = []; curves = {};
  reset();
  const link = new URLSearchParams(location.hash.slice(1));
  for (const [name, low, high] of FILTERS)
    if (link.has(name)) { ranges[name] = link.get(name).split(" ").map(Number); drawSlider(name); }
  $("runs").scrollTop = 0; update();
}
$("size").onchange = () => { location.hash = ""; open($("size").value); };
$("link").onclick = () => {
  const link = new URLSearchParams();
  for (const [name, low, high] of FILTERS) {
    const [from, to] = ranges[name];
    if (FAULT !== "wrong-link" && (from !== low || to !== high)) link.set(name, `${from} ${to}`);
  }
  navigator.clipboard.writeText(location.href.split("#")[0] + "#" + link);
};
$("csv").onclick = () => {
  const lines = [HEAD.join(","), ...(FAULT === "wrong-csv" ? order.slice(1) : order).map(run =>
    HEAD.map(name => cell(name, run) ?? "").join(","))];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  link.download = "runs.csv"; link.click();
};
if (FAULT === "outside") new Image().src = "http://example.com/x.png";
open($("size").value).then(follow);
</script>"""


@functools.cache
def get_campaign(size: str) -> Campaign:
    return load(size)


@functools.cache
def get_runs(size: str) -> bytes:
    columns = get_campaign(size).columns
    return json.dumps(
        {name: [None if np.isnan(one) else one for one in all_] for name, all_ in columns.items()}
    ).encode()


@functools.cache
def open_database() -> sqlite3.Connection:
    folder = Path(os.environ.get("DATA", "."))
    folder.mkdir(parents=True, exist_ok=True)
    path = ":memory:" if fault == "in-memory" else folder / "decisions.sqlite"
    database = sqlite3.connect(path, check_same_thread=False)
    database.execute(
        "CREATE TABLE IF NOT EXISTS decisions"
        " (size TEXT, run INTEGER, decision TEXT, by TEXT, PRIMARY KEY (size, run))"
    )
    return database


def read_decisions(size: str) -> dict[int, dict[str, str]]:
    with lock:
        rows = open_database().execute(
            "SELECT run, decision, by FROM decisions WHERE size = ? ORDER BY run", (size,)
        )
        return {run: {"decision": decision, "by": by} for run, decision, by in rows}


def decide(asked: dict[str, Any]) -> bool:
    """Keep a decision, unless it takes back one that another page has changed since."""
    with lock, open_database() as database:
        found = database.execute(
            "SELECT by FROM decisions WHERE size = ? AND run = ?", (asked["size"], asked["run"])
        ).fetchone()
        if asked["undo"] and found and found[0] != asked["by"]:
            return False
        database.execute(
            "INSERT OR REPLACE INTO decisions VALUES (:size, :run, :decision, :by)", asked
        )
        return True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        address = urlsplit(self.path)
        asked = dict(parse_qsl(address.query))
        if address.path == "/":
            self.answer(make_page().encode(), "text/html; charset=utf-8")
        elif address.path == "/runs":
            size = "5,000 runs" if fault == "small-only" else asked["size"]
            self.answer(get_runs(size))
        elif address.path == "/curve":
            curve = get_campaign(asked["size"]).curve(int(asked["run"]))
            self.answer(json.dumps([None if np.isnan(one) else one for one in curve]).encode())
        elif address.path == "/decisions":
            self.answer(json.dumps(read_decisions(asked["size"])).encode())
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(json.dumps({"done": decide(asked)}).encode())

    def answer(self, content: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_: Any) -> None:
        """Print nothing."""


def make_page() -> str:
    values = {
        "TITLE": "Campaign" if fault == "wrong-title" else "Campaign explorer",
        "SIZES": "".join(f"<option>{size}</option>" for size in SIZES),
        "FAULT": fault,
        "FILTER_LIST": json.dumps(FILTERS),
        "COLUMN_LIST": json.dumps([*INPUTS, *RESULTS]),
        "TIME_LIST": json.dumps(TIMES.tolist()),
        "DECIMAL_LIST": json.dumps(
            {**{name: one[2] for name, one in INPUTS.items()}, **RESULTS}, ensure_ascii=False
        ),
    }
    page = PAGE.replace('"FAULT"', json.dumps(fault))
    for name, value in values.items():
        if name != "FAULT":
            page = page.replace(name, value, 1)
    return page


def main() -> None:
    global fault  # noqa: PLW0603 (one fault for the program)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=FAULTS, default="")
    fault = parser.parse_args().fault
    for size in SIZES:
        get_runs(size)
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
