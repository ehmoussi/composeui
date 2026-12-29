/* the script of `KnobView` in `tests/knob.py`: a slider, its value, and the times it was drawn */
import { shown } from "./scale.js";

export function mount(element, view) {
  const knob = document.createElement("input");
  knob.type = "range";
  knob.className = "test-knob";
  knob.setAttribute("aria-label", view.title);
  const text = document.createElement("output");
  element.append(knob, text);
  window.knobOutline = getComputedStyle(knob).outlineColor;
  const log = (window.knobLog = window.knobLog || []);
  log.push("mount");
  function draw() {
    knob.max = view.maximum;
    knob.value = view.value;
    knob.disabled = !view.is_enabled;
    knob.dataset.refused = view.is_invalid; // a form row's only
    text.textContent = shown(view.value, view.unit);
  }
  draw();
  knob.addEventListener("input", () => {
    view.set("value", Number(knob.value));
    text.textContent = shown(view.value, view.unit);
  });
  text.addEventListener("click", () => view.emit("marked", view.value));
  knob.addEventListener("keydown", (event) => {
    if (event.key === "Delete") view.emit("cleared");
    if (event.key === "Insert") view.emit("marked", "much");
  });
  return {
    update(changedView, changed) {
      log.push("update " + [...changed].join(","));
      draw();
    },
    remove() {
      log.push("remove");
    },
  };
}
