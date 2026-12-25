/* The state of the page, its callbacks in the browser, and what they draw.
 *
 * A callback changes the state, then asks for a drawing. The drawing takes the last state, once for
 * each frame of the screen, and gives it to the components with `set_props`. A chain of callbacks
 * would not follow a drag: Dash starts it again at each move, and shows nothing before the end.
 */
"use strict";

(() => {
  const MASS = ["Mass (g)", "Final temperature (°C)"];
  const PRESSURE = ["Pressure drop (Pa)", "Cost (€)"];
  /** Milliseconds without an answer, before the page says it, and before it asks again. */
  const [LOST, RETRY] = [4000, 8000];
  /** Milliseconds without a change before the parallel axes follow. */
  const PARALLEL_DELAY = 250;
  const NO_CURVE = [];

  // Dash fills `dash_clientside` after it has loaded this file
  const setProps = (id, props) => window.dash_clientside.set_props(id, props);
  const noUpdate = () => window.dash_clientside.no_update;

  // --- The state -------------------------------------------------------------------------------

  /** What the server tells of the runs: see the store `columns`. */
  let columns = null;
  /** The sliders: `{ name, first, last, step }`, those of the results first. */
  let filters = [];
  /** The charts without their data, by the id of their component. */
  let figures = {};
  const campaigns = new Map();
  /** The campaign of the page, a `Runs`. */
  let runs = null;
  let isLinkUsed = false;
  /** The values of the sliders, and the rectangle `[x0, x1, y0, y1]` of each chart of points. */
  let limits = [];
  let selection = {};
  let [current, pointed] = [null, null];
  const decisions = new Decisions();
  const table = new RowSource();
  /** The decisions to show, by run. */
  let decided = new Map();

  function changeRuns() {
    const ranges = limits
      .map(([low, high], index) => ({ ...filters[index], low, high }))
      .filter(({ low, high, first, last }) => low !== first || high !== last);
    for (const [names, range] of [
      [MASS, selection.mass],
      [PRESSURE, selection.pressure],
    ]) {
      if (!range) continue;
      ranges.push({ name: names[0], low: range[0], high: range[1] });
      ranges.push({ name: names[1], low: range[2], high: range[3] });
    }
    runs.filter(ranges);
    if (!runs.isShown(current)) current = null;
    if (!runs.isShown(pointed)) pointed = null;
    draw("runs");
  }

  function changeDecisions() {
    const before = decided;
    decided = decisions.of(runs.size);
    table.decided = decided;
    const isNew = (run) => runs.isShown(run) && before.get(run) !== decided.get(run);
    const isShown = [...before.keys(), ...decided.keys()].some(isNew);
    if (decisions.waiting.length && sentAt === null) send();
    // most decisions of the others are on runs that the page does not show
    draw(isShown ? "marks" : "decisions");
  }

  // --- The drawing -----------------------------------------------------------------------------

  /** What has changed since the last drawing: "runs", "marks" (the decision of a run shown),
   * "decisions" (the others), "current", "pointed" and "curve". */
  let changed = new Set();
  let points = [];
  /** The campaign and the run of the curve that has not come yet. */
  let askedCurve = "";
  /** The curves on "Warm-up", those of the current run then of the pointed run. */
  let shownCurves = [NO_CURVE, NO_CURVE];
  /** The texts and the states of buttons that show, by id. */
  const shown = new Map();
  let parallelTimer = 0;

  function draw(change) {
    if (!changed.size) requestAnimationFrame(drawNow);
    changed.add(change);
  }

  function drawNow() {
    const now = changed;
    changed = new Set();
    showTexts();
    showRows(now);
    if (now.has("runs")) {
      drawHistograms();
      clearTimeout(parallelTimer);
      parallelTimer = setTimeout(drawParallelAxes, PARALLEL_DELAY);
    }
    drawCurves();
    if (now.has("runs") || now.has("marks")) points = getPoints();
    if (now.has("runs") || now.has("pointed")) drawPoints();
    // after a key, the table shows first: the 50,000 marks take longer
    else if (now.has("marks") || now.has("current")) afterFrame(drawPoints);
  }

  /** Wait until the browser has shown what the components have now. */
  function afterFrame(next) {
    requestAnimationFrame(() => setTimeout(next));
  }

  /** Wait for Plotly, which Dash loads after the page: the number of runs would show before them. */
  async function loadCharts() {
    const count = Object.keys(figures).length;
    while (document.querySelectorAll(".js-plotly-plot").length < count) {
      await new Promise(requestAnimationFrame);
    }
  }

  function showTexts() {
    const all = [...decided.values()];
    const [kept, rejected] = ["Kept", "Rejected"].map(
      (decision) => all.filter((one) => one === decision).length,
    );
    const set = (id, name, value) => {
      if (shown.get(id) !== value) setProps(id, { [name]: value });
      shown.set(id, value);
    };
    const tell = (id, text) => set(id, "children", text);
    tell("count", `${runs.rows.length} of ${runs.count} runs`);
    limits.forEach((ends, index) => tell(`filter-${index}-text`, ends.join(" – ")));
    tell("pointed-text", `Pointed: ${pointed ? `run ${pointed}` : "none"}`);
    tell("current-text", `Current: ${current ? `run ${current}` : "none"}`);
    tell("decisions-text", `Kept: ${kept}, rejected: ${rejected}`);
    tell("undo-text", decisions.message);
    set("undo", "disabled", !decisions.done.length);
    set("redo", "disabled", !decisions.undone.length);
  }

  function drawHistograms() {
    for (const [id, ...bars] of [
      ["heights", "Fin height (mm)", 10, 60, 25],
      ["powers", "Power (W)", 20, 120, 20],
    ]) {
      const { data, layout } = figures[id];
      setProps(id, { figure: { data: [{ ...data[0], y: runs.histogram(...bars) }], layout } });
    }
  }

  function drawCurves() {
    const { data, layout } = figures["warm-up"];
    const wanted = [current, pointed];
    const missing = wanted.find((run) => run && !runs.curves.has(run));
    if (missing && askedCurve !== `${runs.size} ${missing}`) {
      askedCurve = `${runs.size} ${missing}`;
      setProps("wanted-curve", { data: { size: runs.size, run: missing } });
    }
    const curves = wanted.map((run) => runs.curves.get(run) ?? NO_CURVE);
    if (curves.every((curve, index) => curve === shownCurves[index])) return;
    shownCurves = curves;
    const lines = data.map((line, index) => ({ ...line, y: curves[index] }));
    setProps("warm-up", { figure: { data: lines, layout } });
  }

  /** Get the points of the four traces of `figures.py`: not shown, shown, kept and rejected. */
  function getPoints() {
    const groups = runs.inside.slice();
    for (const [run, decision] of decided) {
      if (runs.isShown(run)) groups[run - 1] = decision === "Kept" ? 2 : 3;
    }
    const size = runs.count > 10000 ? 3 : 5;
    const sizes = [size, size, 10, 10];
    return [MASS, PRESSURE].map((names) =>
      runs.points(...names, groups, sizes.length).map((values, index) => {
        return { values, size: sizes[index] };
      }),
    );
  }

  function drawPoints() {
    for (const [index, id, names] of [
      [0, "mass", MASS],
      [1, "pressure", PRESSURE],
    ]) {
      const { data, layout } = figures[id];
      const traces = points[index].map(({ values, size }, trace) => {
        return { ...data[trace], ...values, marker: { ...data[trace].marker, size } };
      });
      const [x0, x1, y0, y1] = selection[id] ?? [];
      const shapes = [{ ...layout.shapes[0], visible: Boolean(selection[id]), x0, x1, y0, y1 }];
      const annotations = [current, pointed].map((run, mark) =>
        placeMark(layout.annotations[mark], run, names),
      );
      setProps(id, { figure: { data: traces, layout: { ...layout, shapes, annotations } } });
    }
  }

  /** Move a mark to a run, or hide it. */
  function placeMark(mark, run, [xName, yName]) {
    const y = run && runs.value(yName, run);
    return y ? { ...mark, visible: true, x: runs.value(xName, run), y } : mark;
  }

  /** Draw the lines once the gesture pauses: 50,000 of them would slow the other charts down. */
  function drawParallelAxes() {
    const { data, layout } = figures.parallel;
    const [lines] = data;
    const values = runs.lines(lines.dimensions.map((_, index) => filters[index].name));
    const dimensions = lines.dimensions.map((dimension, index) => {
      const { first, last } = filters[index];
      const [low, high] = limits[index];
      const constraintrange = low === first && high === last ? undefined : [low, high];
      return { ...dimension, values: values[index], constraintrange };
    });
    setProps("parallel", { figure: { data: [{ ...lines, dimensions }], layout } });
  }

  // --- The table -------------------------------------------------------------------------------

  function showRows(now) {
    const grid = dash_ag_grid.getApi("table");
    if (now.has("runs")) grid.refreshInfiniteCache();
    else if (now.has("marks")) grid.refreshCells({ columns: ["decision"] });
    if (now.has("current")) markCurrentRow();
  }

  /** Select the row of the current run, if the grid has it: a row that comes later calls this. */
  function markCurrentRow() {
    const grid = dash_ag_grid.getApi("table");
    const place = current ? runs.rows.indexOf(current - 1) : -1;
    const row = place < 0 ? null : grid.getDisplayedRowAtIndex(place);
    if (row?.data?.[0] === current) {
      if (!row.isSelected()) row.setSelected(true);
    } else {
      for (const other of grid.getSelectedNodes()) other.setSelected(false);
    }
  }

  const functions = (window.dashAgGridFunctions = window.dashAgGridFunctions || {});
  functions.decisionOf = ({ data }) => (data && decided.get(data[0])) || "";
  functions.markCurrentRow = markCurrentRow;
  functions.pickRow = ({ data }) => {
    if (data) current = data[0];
    draw("current");
    // the grid gives the focus to the row, which goes away with it
    document.getElementById("runs").focus({ preventScroll: true });
  };

  // --- The keys and the buttons ----------------------------------------------------------------

  const decide = (decision) => current && decisions.decide(runs.size, current, decision);
  const actions = {
    keep: () => decide("Kept"),
    reject: () => decide("Rejected"),
    clear: () => decide(""),
    undo: () => decisions.undo(),
    redo: () => decisions.redo(),
  };
  const keys = { k: "keep", r: "reject", u: "clear" };

  /** The clicks that each button has had. */
  const pressed = new Map();

  function act(name) {
    if (!runs) return;
    actions[name]();
    changeDecisions();
  }

  /** Go to the next row, or to the previous one. */
  function move(step) {
    const place = current ? runs.rows.indexOf(current - 1) + step : 0;
    if (place < 0 || place >= runs.rows.length) return;
    current = runs.rows[place] + 1;
    dash_ag_grid.getApi("table").ensureIndexVisible(place);
    draw("current");
  }

  function onKey(event) {
    const key = event.key.toLowerCase();
    const isCommand = event.ctrlKey || event.metaKey;
    if (!runs || event.altKey) return;
    if (isCommand && key === "z") {
      act(event.shiftKey ? "redo" : "undo");
    } else if (isCommand || !event.target.closest("#runs")) {
      return;
    } else if (key === "arrowdown" || key === "arrowup") {
      move(key === "arrowdown" ? 1 : -1);
    } else if (key in keys) {
      act(keys[key]);
    } else {
      return;
    }
    event.preventDefault();
  }

  // --- The server ------------------------------------------------------------------------------

  /** When the page sent the request that has no answer yet. */
  let sentAt = null;
  /** When it sent the first one that has no answer. */
  let silentSince = null;
  let lastAnswer = null;
  let lastNews = null;

  /** Send the decisions that the server does not have, and ask for those of the others. */
  function send() {
    sentAt = Date.now();
    silentSince ??= sentAt;
    const { page, since, waiting } = decisions;
    setProps("outbox", { data: { page, since, requests: waiting } });
  }

  // --- The callbacks ---------------------------------------------------------------------------

  const explorer = {
    async start(_page, size, facts, ...charts) {
      columns = facts;
      filters = Object.entries(facts.filters).map(([name, [first, last, step]]) => {
        return { name, first, last, step };
      });
      const ids = window.dash_clientside.callback_context.states_list.slice(2);
      figures = Object.fromEntries(ids.map(({ id }, index) => [id, charts[index]]));
      document.addEventListener("keydown", onKey);
      const grid = await dash_ag_grid.getApiAsync("table");
      grid.setGridAriaProperty("label", "Runs");
      const linked = new URLSearchParams(window.location.search).get("size");
      return linked in facts.addresses ? linked : size;
    },

    async openCampaign(size) {
      if (!campaigns.has(size)) {
        campaigns.set(size, await Runs.fetch(size, columns.addresses[size], columns.decimals));
      }
      await loadCharts();
      const isFirst = !runs;
      runs = campaigns.get(size);
      [current, pointed] = [null, null];
      table.open(runs);
      decisions.forget();
      changeDecisions();
      if (isFirst) dash_ag_grid.getApi("table").setGridOption("datasource", table);
      return size;
    },

    resetFilters() {
      const link = new URLSearchParams(isLinkUsed ? "" : window.location.search);
      isLinkUsed = true;
      limits = filters.map(
        ({ name, first, last }) => link.get(name)?.split(" ").map(Number) ?? [first, last],
      );
      selection = JSON.parse(link.get("selection") ?? "{}");
      changeRuns();
      return limits;
    },

    filter(...values) {
      if (!runs) return;
      limits = values;
      changeRuns();
    },

    /** Do what the buttons ask, once for each click since the last call. */
    press(...counts) {
      const { inputs_list: buttons } = window.dash_clientside.callback_context;
      buttons.forEach(({ id }, index) => {
        for (let count = pressed.get(id) ?? 0; count < (counts[index] ?? 0); count++) act(id);
        pressed.set(id, counts[index] ?? 0);
      });
    },

    /** Move the sliders to what the user drags on the parallel axes. */
    narrow([edits]) {
      return figures.parallel.data[0].dimensions.map((_, index) => {
        const range = edits[`dimensions[${index}].constraintrange`];
        if (range === undefined) return noUpdate();
        const { first, last, step } = filters[index];
        const toStep = (value) => Number((Math.round(value / step) * step).toFixed(1));
        const [low, high] = (range?.flat() ?? [first, last]).map(toStep);
        return [Math.max(low, first), Math.min(high, last)];
      });
    },

    /** Take the rectangle that the user has just drawn, after the one of the page. */
    selectMass: (event) => select("mass", event),
    selectPressure: (event) => select("pressure", event),
    clearMass: () => clearSelection("mass"),
    clearPressure: () => clearSelection("pressure"),

    point(mass, pressure) {
      const run = (mass ?? pressure)?.points[0]?.customdata ?? null;
      if (!runs || run === pointed || (run && !runs.isShown(run))) return;
      pointed = run;
      draw("pointed");
    },

    receiveCurve({ size, run, temperatures }) {
      campaigns.get(size).curves.set(run, temperatures);
      askedCurve = "";
      draw("curve");
    },

    /** Take an answer of the server, what it tells by itself, or both when they come together. */
    receive(answer, news) {
      let isLate = false;
      const fresh = [answer !== lastAnswer && answer, news !== lastNews && news].filter(Boolean);
      if (answer && answer !== lastAnswer) {
        [sentAt, silentSince] = [null, null];
        decisions.receive(answer);
      }
      if (news && news !== lastNews) isLate = decisions.receive(news);
      [lastAnswer, lastNews] = [answer, news];
      // most answers tell nothing: they only show that the server is there
      if (runs && fresh.some(({ changes, saved }) => changes.length || saved?.length)) {
        changeDecisions();
      }
      // the decisions made while the page waited for this answer
      if ((isLate || decisions.waiting.length) && sentAt === null) send();
    },

    checkConnection() {
      const isSilent = sentAt !== null && Date.now() - sentAt > RETRY;
      if (isSilent) {
        // the request of a curve can be lost too
        askedCurve = "";
        draw("curve");
      }
      if (sentAt === null || isSilent) send();
      return Date.now() - silentSince > LOST
        ? "Connection lost: the decisions wait here until the network is back"
        : "";
    },

    async copyLink() {
      const link = new URLSearchParams({ size: runs.size, selection: JSON.stringify(selection) });
      limits.forEach((value, index) => link.set(filters[index].name, value.join(" ")));
      const { origin, pathname } = window.location;
      await navigator.clipboard.writeText(`${origin}${pathname}?${link}`);
    },

    downloadCsv() {
      const lines = Array.from(runs.rows, (index) => [
        ...table.getCells(index + 1),
        decided.get(index + 1) ?? "",
      ]);
      const content = [["Run", ...runs.names, "Decision"], ...lines, []].join("\n");
      return { content, filename: "runs.csv", type: "text/csv" };
    },
  };

  function select(id, event) {
    const drawn = event?.shapes?.[1];
    if (!drawn) return;
    const sort = (one, other) => [Math.min(one, other), Math.max(one, other)];
    selection = {
      ...selection,
      [id]: [...sort(drawn.x0, drawn.x1), ...sort(drawn.y0, drawn.y1)],
    };
    changeRuns();
  }

  function clearSelection(id) {
    if (!selection[id]) return;
    selection = { ...selection, [id]: null };
    changeRuns();
  }

  window.dash_clientside = Object.assign({}, window.dash_clientside, { explorer });
})();
