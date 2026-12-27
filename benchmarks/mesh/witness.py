# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "pyvista==0.49.3", "vtk==9.7.3"]
# ///
"""A plain app that does what `SPEC.md` says, to check `acceptance.py` itself.

It is no framework's app: it is not measured, and the developers of the apps don't get it. VTK draws
each image on the server. `--fault` breaks one rule of the text, which a check of `acceptance.py`
must then find:

    PORT=8000 uv run witness.py --fault camera-reset
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import io
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import numpy as np
import pyvista as pv
import vtk
from part import FIELDS, GROUPS, SIZES, Part, build

#: each fault, and the words of the check that must find it
FAULTS = {
    "clipped": "First image", "tilted-colors": "First image", "no-state": "Page",
    "scale-of-step": "Scale", "scale-to-highest": "Scale", "wrong-limits": "Page",
    "field-moves": "Field",
    "camera-reset": "Camera", "no-wheel": "Camera", "no-drag": "Camera",
    "no-loading": "Sizes", "lost-step": "Sizes", "short-burst": "Quick changes",
    "shared-step": "Two sessions", "shared-camera": "Two sessions", "outside": "Network",
    "dead-edges": "Edges", "dead-group": "Layers", "swells-up": "Deformation",
    "dead-outline": "Undeformed shape", "wrong-half": "Cut", "fixed-plane": "Cut position",
    "dead-range": "Low and High", "wrong-value": "Value", "side-view": "Front view",
    "empty-file": "Save image",
}  # fmt: skip
#: seconds that a large mesh takes at least, so that the page has time to say that it loads
SLOW = 2.5
VIEW = (900, 640)
drawing = ThreadPoolExecutor(1)  # VTK's window belongs to a thread
last: dict[str, str] = {}
loaded: set[str] = set()
fault = ""

PAGE = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Pipe in 3D</title>
<style>body { font: 14px sans-serif; margin: 12px; display: flex; gap: 20px }
form { width: 260px; display: grid; gap: 7px; align-content: start }
img { user-select: none }</style>
<form onsubmit="return false"><h1>Pipe in 3D</h1>
<label>Size <select name="size">SIZES</select></label>
<label>Field <select name="field">FIELDS</select></label>
<label>Step <input name="step" type="number" min="0" max="20" value="20"></label>
<label><input name="edges" type="checkbox"> Edges</label>
<label><input name="inner" type="checkbox" checked> Inner layer</label>
<label><input name="outer" type="checkbox" checked> Outer layer</label>
<label>Deformation <input name="factor" type="number" value="0"></label>
<label><input name="outline" type="checkbox"> Undeformed shape</label>
<label><input name="cut" type="checkbox"> Cut</label>
<label>Cut position (mm) <input name="plane" type="number" value="0"></label>
<label>Low <input name="low" type="number" step="any"></label>
<label>High <input name="high" type="number" step="any"></label>
<button type="button" id="front">Front view</button><a id="save" download="pipe.png">Save image</a>
<p id="loading"></p><p id="shown"></p><p id="value">Value: -</p></form>
<img id="view" alt="Pipe" width="900" height="640" draggable="false">
<script>
const fault = "FAULT", limits = LIMITS, start = { azimuth: 38, elevation: 24, zoom: 1 };
const form = document.forms[0], view = document.getElementById("view");
const say = (id, text) => { document.getElementById(id).textContent = text };
let camera = { ...start }, busy = false, again = false, size = "", changed = 0;
const range = () => { [form.low.value, form.high.value] = limits[form.field.value] };
const address = path => {
  const query = new URLSearchParams(camera);
  for (const control of form.querySelectorAll("[name]"))
    query.set(control.name, control.type === "checkbox" ? Number(control.checked) : control.value);
  return `${path}?${query}`;
};
async function draw() {
  if (busy) { again = true; return }
  busy = true;
  const asked = form.size.value, field = form.field.value, step = form.step.value;
  const [low, high] = [form.low.value, form.high.value];
  if (asked !== size && fault !== "no-loading") say("loading", `Loading ${asked}`);
  const image = await (await fetch(address("/image"))).blob();
  view.src = URL.createObjectURL(image);
  await view.decode();
  size = asked;
  say("loading", "");
  const end = fault === "wrong-limits" ? 100 : Number(high);
  if (fault !== "no-state")
    say("shown", `Shown: ${asked}, ${field}, step ${step}, `
      + `${Number(low).toFixed(1)} to ${end.toFixed(1)}`);
  document.getElementById("save").href = address("/file");
  busy = false;
  if (again) { again = false; if (fault !== "lost-step" || step === form.step.value) draw() }
}
form.addEventListener("change", event => {
  const name = event.target.name, now = performance.now();
  if (name === "field") range();
  if (name === "step" && fault === "camera-reset") camera = { ...start };
  const isQuick = now - changed < 250;
  changed = now;
  if (name === "step" && fault === "short-burst" && isQuick) return;
  draw();
});
document.getElementById("front").onclick = () => {
  camera = { azimuth: fault === "side-view" ? 90 : 0, elevation: 0, zoom: 1 }; draw() };
let from = null;
view.onpointerdown = event => { from = event; view.setPointerCapture(event.pointerId) };
view.onpointerup = () => { from = null };
view.onpointermove = async event => {
  if (from && fault !== "no-drag") {
    camera.azimuth -= (event.x - from.x) / 3; camera.elevation += (event.y - from.y) / 3;
    from = event; draw(); return;
  }
  const box = view.getBoundingClientRect();
  const place = `&px=${event.x - box.x}&py=${event.y - box.y}`;
  say("value", `Value: ${await (await fetch(address("/value") + place)).text()}`);
};
view.onwheel = event => {
  event.preventDefault();
  if (fault !== "no-wheel") { camera.zoom *= Math.exp(-event.deltaY / 800); draw() }
};
if (fault === "outside") fetch("https://example.com/").catch(() => {});
range(); draw();
</script></html>"""


@functools.lru_cache
def get_part(size: str) -> Part:
    return build(size)


@functools.lru_cache(8)
def get_surface(size: str, inner: bool, outer: bool, plane: float | None) -> Part:
    """Get the outside of what shows, in quadrangles and triangles, as a `Part`."""
    part = get_part(size)
    kept = np.isin(part.groups, [group for group, on in enumerate((inner, outer)) if on])
    if plane == 0:
        side = 1 if fault == "wrong-half" else -1
        kept &= (side * part.points[part.cells][:, :, 0] >= 0).all(axis=1)
    cells = part.cells[kept]
    lines = np.column_stack([np.full(len(cells), 8), cells]).ravel()
    grid = pv.UnstructuredGrid(
        lines, np.full(len(cells), vtk.VTK_HEXAHEDRON, np.uint8), part.points
    )
    if plane:
        grid = grid.clip("x", origin=(plane, 0, 0))
    surface = grid.extract_surface(algorithm="dataset_surface")
    return dataclasses.replace(part, points=np.asarray(surface.points), cells=surface.faces)


def make_plotter(asked: dict[str, str], *, legend: bool) -> tuple[pv.Plotter, pv.PolyData]:
    if fault == "shared-step":
        asked = {**asked, "step": last.setdefault("step", asked["step"])}
    field, step = asked["field"], int(asked["step"])
    factor, on = float(asked["factor"] or 0), {name: value == "1" for name, value in asked.items()}
    plane = None if not on["cut"] else 0.0 if fault == "fixed-plane" else float(asked["plane"] or 0)
    outer = on["outer"] or fault == "dead-group"
    plotter = pv.Plotter(off_screen=True, window_size=list(VIEW))
    plotter.set_background("white")
    limits = (float(asked["low"]), float(asked["high"]))
    if fault == "dead-range":
        limits = get_part(asked["size"]).limits(field)
    if fault == "scale-of-step":
        values = get_part(asked["size"]).values(field, step)
        limits = (float(values.min()) - 1e-3 * (20 - step), float(values.max()))
    if fault == "scale-to-highest" and step:
        limits = (0, float(get_part(asked["size"]).values(field, step).max()))
    surface = pv.PolyData()
    if on["inner"] or outer:
        shape = get_surface(asked["size"], on["inner"], outer, plane)
        moves = shape.displacements(step) * (-1 if fault == "swells-up" else 1)
        surface = pv.PolyData(shape.points + factor * moves, shape.cells)
        surface["values"] = shape.values(field, step)
        if fault == "tilted-colors":
            surface["values"] = np.full(len(shape.points), limits[1])
        edges = on["edges"] and fault != "dead-edges"
        plotter.add_mesh(
            surface, scalars="values", clim=limits, cmap="viridis", show_edges=edges,
            show_scalar_bar=False,
        )  # fmt: skip
        if legend:
            plotter.add_scalar_bar(field, color="black", height=0.07, position_y=0.02)
    if on["outline"] and fault != "dead-outline":
        still = get_surface(asked["size"], True, True, None)  # noqa: FBT003 (a key)
        ring = pv.PolyData(still.points, still.cells).extract_feature_edges(40)
        plotter.add_mesh(ring, color="gray", line_width=2)
    azimuth, elevation = (math.radians(float(asked[name])) for name in ("azimuth", "elevation"))
    away = 900 / float(asked["zoom"]) / (3 if fault == "clipped" else 1)
    if fault == "field-moves":
        away *= 1 + 0.15 * FIELDS.index(field)
    direction = (math.cos(elevation) * math.sin(azimuth), math.sin(elevation))
    direction = (*direction, math.cos(elevation) * math.cos(azimuth))
    middle = np.array([0, 0, 200.0])
    up = (0, 1 if math.cos(elevation) > 0 else -1, 0)
    plotter.camera_position = [tuple(middle + away * np.array(direction)), tuple(middle), up]
    plotter.camera.clipping_range = (1, 5000)
    return plotter, surface


def draw(asked: dict[str, str], *, legend: bool = True) -> bytes:
    if fault == "shared-camera":
        names = ("azimuth", "elevation", "zoom")
        if any(asked[name] != start for name, start in zip(names, ("38", "24", "1"), strict=True)):
            last.update({name: asked[name] for name in names})
        asked = {**asked, **last}
    plotter, _ = make_plotter(asked, legend=legend)
    file = io.BytesIO()
    plotter.screenshot(file)
    plotter.close()
    return file.getvalue()


def pick(asked: dict[str, str]) -> str:
    plotter, surface = make_plotter(asked, legend=False)
    plotter.render()
    picker = vtk.vtkCellPicker()
    hit = picker.Pick(float(asked["px"]), VIEW[1] - float(asked["py"]), 0, plotter.renderer)
    place = picker.GetPickPosition()
    plotter.close()
    if not hit:
        return "-"
    value = float(surface["values"][surface.find_closest_point(place)])
    return f"{value + (40 if fault == 'wrong-value' else 0):.1f}"


class Handler(BaseHTTPRequestHandler):
    """The page, its images, and the value under the pointer."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        address = urlsplit(self.path)
        asked = dict(parse_qsl(address.query, keep_blank_values=True))
        kind = "image/png"
        if address.path == "/image":
            if asked["size"] == "Large" and "Large" not in loaded:
                time.sleep(SLOW)  # not in the thread that draws: the other pages stay quick
                loaded.add("Large")
            content = drawing.submit(draw, asked).result()
        elif address.path == "/file":
            content = b"" if fault == "empty-file" else drawing.submit(draw, asked).result()
        elif address.path == "/value":
            kind, content = "text/plain", drawing.submit(pick, asked).result().encode()
        elif address.path == "/":
            kind, content = "text/html; charset=utf-8", make_page().encode()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_: Any) -> None:
        pass


def make_page() -> str:
    limits = {name: [round(end, 4) for end in get_part("Small").limits(name)] for name in FIELDS}
    page = PAGE.replace("FAULT", fault).replace("LIMITS", json.dumps(limits))
    for word, names in (("SIZES", SIZES), ("FIELDS", FIELDS)):
        page = page.replace(word, "".join(f"<option>{name}</option>" for name in names))
    return page


def main() -> None:
    global fault  # noqa: PLW0603 (a script)
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--fault", choices=FAULTS, default="")
    fault = parser.parse_args().fault
    assert len(GROUPS) == 2  # noqa: PLR2004 (the two checkboxes)
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()


if __name__ == "__main__":
    main()
