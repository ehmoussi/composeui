# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""A small page that only draws the pipe, with WebGL: what `measure.py` reads at best on a machine.

It does "What every app does" of `SPEC.md`, and none of the features. It is no framework's app, and
the developers of the apps don't get it. It also checks that `acceptance.py` reads a canvas, and one
inside an `<iframe>` with `--iframe`:

    PORT=8000 uv run baseline.py
"""

from __future__ import annotations

import argparse
import functools
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlsplit

import numpy as np
from part import FIELDS, SIZES, Part, build

if TYPE_CHECKING:
    from numpy.typing import NDArray

#: the corners of the six faces of a hexahedron, seen from outside
FACES = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
in_iframe = False

PAGE = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Pipe in 3D</title>
<style>body { font: 14px sans-serif; margin: 12px; display: flex; gap: 20px }
form { width: 260px; display: grid; gap: 8px; align-content: start } iframe { border: 0 }</style>
<form onsubmit="return false"><h1>Pipe in 3D</h1>
<label>Size <select name="size">SIZES</select></label>
<label>Field <select name="field">FIELDS</select></label>
<label>Step <input name="step" type="number" min="0" max="20" value="20"></label>
<p id="loading"></p><p id="shown"></p></form>
<div role="img" aria-label="Pipe" style="width: 900px; height: 640px">VIEW</div>
<script type="module">
const limits = LIMITS, form = document.forms[0];
const say = (id, text) => { document.getElementById(id).textContent = text };
const frame = document.querySelector("iframe");
const find = () => (frame ? frame.contentDocument : document).querySelector("canvas");
while (!find()) await new Promise(done => { setTimeout(done, 10) });
const canvas = find();
const gl = canvas.getContext("webgl2", { antialias: true });
const compile = (kind, source) => {
  const shader = gl.createShader(kind);
  gl.shaderSource(shader, "#version 300 es\\nprecision highp float;" + source);
  gl.compileShader(shader);
  gl.attachShader(program, shader);
};
const program = gl.createProgram();
compile(gl.VERTEX_SHADER, `
in vec3 place; in float value; uniform mat3 turn; uniform float zoom; uniform vec2 ends;
out float share; out vec3 seen;
void main() {
  seen = turn * (place - vec3(0, 0, 200));
  share = (value - ends.x) / (ends.y - ends.x);
  float away = 900. / zoom - seen.z;
  gl_Position = vec4(seen.xy * vec2(640. / 900., 1.) / .268, away - 20., away);
}`);
compile(gl.FRAGMENT_SHADER, `
in float share; in vec3 seen; out vec4 color;
void main() {
  vec3 normal = normalize(cross(dFdx(seen), dFdy(seen)));
  vec3 low = vec3(.15, .25, .85), middle = vec3(.2, .8, .45), high = vec3(.95, .75, .1);
  float s = clamp(share, 0., 1.);
  vec3 tint = s < .5 ? mix(low, middle, 2. * s) : mix(middle, high, 2. * s - 1.);
  color = vec4(tint * (.45 + .55 * abs(normal.z)), 1);
}`);
gl.linkProgram(program);
gl.useProgram(program);
gl.enable(gl.DEPTH_TEST);
gl.clearColor(1, 1, 1, 1);
const buffers = [gl.createBuffer(), gl.createBuffer(), gl.createBuffer()];
["place", "value"].forEach((name, index) => {
  const where = gl.getAttribLocation(program, name);
  gl.enableVertexAttribArray(where);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffers[index]);
  gl.vertexAttribPointer(where, index ? 1 : 3, gl.FLOAT, false, 0, 0);
});
gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffers[2]);
let azimuth = 38, elevation = 24, zoom = 1, count = 0, size = "", number = 0, planned = false;
const draw = () => {
  planned = false;
  const [a, e] = [azimuth, elevation].map(angle => angle * Math.PI / 180);
  const [ca, sa, ce, se] = [Math.cos(a), Math.sin(a), Math.cos(e), Math.sin(e)];
  const turn = [ca, -se * sa, ce * sa, 0, ce, se, -sa, -se * ca, ce * ca];
  gl.uniformMatrix3fv(gl.getUniformLocation(program, "turn"), false, turn);
  gl.uniform1f(gl.getUniformLocation(program, "zoom"), zoom);
  gl.uniform2fv(gl.getUniformLocation(program, "ends"), limits[form.field.value]);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, 0);
};
const plan = () => { if (!planned) { planned = true; requestAnimationFrame(draw) } };
const get = async path => (await fetch(path)).arrayBuffer();
async function show() {
  const mine = ++number;
  const [asked, field, step] = [form.size, form.field, form.step].map(one => one.value);
  const query = new URLSearchParams({ size: asked, field, step });
  if (asked !== size) say("loading", `Loading ${asked}`);
  const values = get(`/values?${query}`);
  const mesh = asked === size ? [] : [get(`/places?${query}`), get(`/faces?${query}`)];
  const [now, places, faces] = await Promise.all([values, ...mesh]);
  if (mine !== number) return;
  if (places) {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers[0]);
    gl.bufferData(gl.ARRAY_BUFFER, places, gl.STATIC_DRAW);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, faces, gl.STATIC_DRAW);
    [count, size] = [faces.byteLength / 4, asked];
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, buffers[1]);
  gl.bufferData(gl.ARRAY_BUFFER, now, gl.DYNAMIC_DRAW);
  draw();
  const [low, high] = limits[field];
  say("loading", "");
  say("shown", `Shown: ${asked}, ${field}, step ${step}, ${low.toFixed(1)} to ${high.toFixed(1)}`);
}
form.addEventListener("change", show);
let from = null;
canvas.onpointerdown = event => { from = event; canvas.setPointerCapture(event.pointerId) };
canvas.onpointerup = () => { from = null };
canvas.onpointermove = event => {
  if (!from) return;
  azimuth -= (event.clientX - from.clientX) / 3;
  elevation += (event.clientY - from.clientY) / 3;
  from = event;
  plan();
};
canvas.onwheel = event => { event.preventDefault(); zoom *= Math.exp(-event.deltaY / 800); plan() };
show();
</script></html>"""
CANVAS = '<canvas width="900" height="640" style="display: block"></canvas>'


@functools.lru_cache
def get_outside(size: str) -> tuple[Part, NDArray[np.intp], NDArray[np.uint32]]:
    """Get the mesh, the nodes on its outside, and two triangles for each quadrangle there."""
    part = build(size)
    faces = np.concatenate([part.cells[:, corners] for corners in FACES])
    corners = np.sort(faces, axis=1).astype(np.int64)
    keys = corners[:, 0] << 42 | corners[:, 1] << 21 | corners[:, 2]
    _, first, count = np.unique(keys, return_index=True, return_counts=True)
    outside = faces[first[count == 1]]
    nodes, numbers = np.unique(outside, return_inverse=True)
    triangles = numbers.reshape(-1, 4)[:, [0, 1, 2, 0, 2, 3]].astype(np.uint32)
    return part, nodes, triangles


def get_values(size: str, field: str, step: int) -> bytes:
    part, nodes, _ = get_outside(size)
    return part.values(field, step)[nodes].tobytes()


class Handler(BaseHTTPRequestHandler):
    """The page, and the arrays that it draws."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        address = urlsplit(self.path)
        asked = dict(parse_qsl(address.query))
        kind = "application/octet-stream"
        if address.path == "/":
            kind, content = "text/html; charset=utf-8", make_page().encode()
        elif address.path == "/places":
            part, nodes, _ = get_outside(asked["size"])
            content = part.points[nodes].tobytes()
        elif address.path == "/faces":
            content = get_outside(asked["size"])[2].tobytes()
        elif address.path == "/values":
            content = get_values(asked["size"], asked["field"], int(asked["step"]))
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
    inside = f"<style>body {{ margin: 0 }}</style>{CANVAS}".replace('"', "&quot;")
    view = f'<iframe width="900" height="640" srcdoc="{inside}"></iframe>' if in_iframe else CANVAS
    limits = {name: get_outside("Small")[0].limits(name) for name in FIELDS}
    page = PAGE.replace("VIEW", view).replace("LIMITS", json.dumps(limits))
    for word, names in (("SIZES", SIZES), ("FIELDS", FIELDS)):
        page = page.replace(word, "".join(f"<option>{name}</option>" for name in names))
    return page


def main() -> None:
    global in_iframe  # noqa: PLW0603 (a script)
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    parser.add_argument("--iframe", action="store_true", help="Draw inside an <iframe>.")
    in_iframe = parser.parse_args().iframe
    for size in SIZES:
        get_outside(size)
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), Handler).serve_forever()


if __name__ == "__main__":
    main()
