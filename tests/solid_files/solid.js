// draws the cylinder of tests/solid.py with the page's 3D scenes
const { ComposeUI, htmx } = window;
window.solidFailures = 0;

customElements.define("test-solid", class extends HTMLElement {
  connectedCallback() {
    this.draw().catch(() => { window.solidFailures += 1; });
  }

  disconnectedCallback() {
    this.scene?.remove();
    this.scene = undefined;
  }

  async draw() {
    const scenes = await ComposeUI.loadScenes();
    const address = "/_composeui/widget/" + this.parentElement.id;
    const answer = await ComposeUI.fetch(
      address + "/data/points?version=" + encodeURIComponent(this.dataset.version));
    const values = new Float32Array(await answer.arrayBuffer());
    if (!this.isConnected) return; // another element took its place meanwhile
    const points = scenes.newPoints(values);
    const count = values.length / 3;
    // two triangles per side, an edge up each corner, and a dot at its top
    const triangles = [], edges = [], tops = [];
    for (let low = 0; low < count; low += 2) {
      const next = (low + 2) % count;
      triangles.push(low, next, low + 1, next, next + 1, low + 1);
      edges.push(low, low + 1);
      tops.push(low + 1);
    }
    const faces = new Uint32Array(triangles);
    const normals = Int8Array.from(values, (value, at) => at % 3 === 2 ? 0 : value * 127);
    const sideAt = (x, y) => {
      const hit = scenes.nearestTriangle(values, faces, scene.rayAt(x, y));
      return hit === null ? null : Math.floor(hit.index / 2);
    };
    const scene = this.scene = scenes.create(this, {
      ambient: 0.2, lamp: [0, 0, 1], hasMiddlePan: true,
    }, {
      pivotAt: () => this.pivot ?? null, // what a test sets
      themed: () => show(),
      drawn: () => {
        const spot = scene.spotAt(top);
        label.hidden = spot === null;
        if (spot !== null) label.style.transform = `translate(${spot.x}px, ${spot.y}px)`;
      },
      clicked: (x, y) => {
        const side = sideAt(x, y);
        if (side === null) return;
        htmx.ajax("post", address, {
          source: this, values: { event: "side", side: side }, swap: "none",
        });
      },
      textAt: (x, y, signal) => {
        const side = sideAt(x, y);
        return side === null ? null : ComposeUI.fetch(address + "/place-text?side=" + side, signal)
          .then((text) => text.text());
      },
    });
    // a label at the top of the first edge
    const top = scenes.pointAt(values, 1);
    const label = document.createElement("span");
    label.textContent = "Top";
    label.style.cssText = "position: absolute; left: 0; top: 0";
    scene.overlay().append(label);
    const shape = scene.addFaces(
      points, faces, this.dataset.smooth === "True" ? normals : undefined);
    shape.setColor(scenes.rgb("#3060f0"), 1);
    const lines = scene.addLines(points, new Uint32Array(edges));
    lines.setColor(scenes.rgb("#00c000"), 1);
    lines.setLit(false);
    lines.width = 2;
    const dots = scene.addDots(points, new Uint32Array(tops));
    dots.setColor(scenes.rgb("#ff0000"), 1);
    dots.width = 12;
    this.shapes = [shape, lines, dots];
    const dress = (background) => scene.setBackground(background.map((value) => value / 255));
    const show = () => { dress(scenes.backgroundOf(this)); scene.draw(); };
    scene.setCamera(scene.fitted({ direction: [1, 0.3, 0.3], viewUp: [0, 0, 1], angle: 30 }), 30);
    show();
    this.parentElement.querySelector("button").onclick = () => {
      scene.saveImage({
        title: this.dataset.title, name: "solid", dress: dress,
        over: (context) => {
          const spot = scene.spotAt(top);
          context.fillStyle = "#ff00ff";
          context.fillRect(spot.x - 10, spot.y - 10, 20, 20);
        },
      });
    };
  }
});
