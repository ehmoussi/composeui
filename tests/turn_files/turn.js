// draws the turn button of tests/turn.py: its HTML comes from a web renderer
window.turnRuns = (window.turnRuns || 0) + 1;
window.turnWidths = [];
const step = window.turnStep;
customElements.define("test-turn", class extends HTMLElement {
  connectedCallback() {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Turn " + this.dataset.name;
    button.onclick = () => {
      const input = this.querySelector("input");
      input.value = Number(input.value) + step;
      input.dispatchEvent(new Event("turned"));
    };
    this.append(button);
    // an element that its view hides has none
    if (!this.closest("[data-cui][hidden]")) window.turnWidths.push(button.offsetWidth);
  }
});
