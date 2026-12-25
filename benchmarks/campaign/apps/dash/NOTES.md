# Notes

**Design.** The server gives the runs once, a curve at a time, and the decisions. The browser does the rest: filters, histograms, sort, keys, undo. `app.py` holds the layout and the callbacks, `figures.py` the charts without data, `runs.py` the packed columns, `decisions.py` the SQLite file, `assets/` the browser code.

**Filters** are computed in the browser for both sizes, as "Clientside Callbacks" advises for frequent callbacks and large data. A clientside callback changes the state of the page, then one drawing per frame gives the components their data with `set_props`.

**Sent for each gesture.** Opening a size: its columns, as compressed 16-bit whole numbers, from a route of our own (`/runs/0`), which the browser caches. A filter, a selection, a sort, a scroll: nothing. A pointed or current run: its curve, once. A decision: those not confirmed yet, one request at a time. Every 2 s: a small request that finds a lost connection and gets missed decisions.

**Decisions.** `$DATA/decisions.sqlite` has a row per change; the last one wins. Each page numbers its decisions and sends them again until they are confirmed. The server refuses an "Undo" when another page has changed the run since. A colleague's decision comes by a persistent WebSocket callback, which Dash's shared storage wakes up.

**Server.** One `uvicorn` process, as in the `Procfile` of "WebSocket Callbacks". Not at their default: `backend="fastapi"` (persistent callbacks need it), `shared_storage` (wakes the pages up), `compress=True` (1.8 MB for a first visit, not 7.5), `update_title=None` (the title would flicker), `--log-level warning` (no line per request).

**Levels**

| Level | Part |
| --- | --- |
| 1 | sliders, buttons, texts, link, download (Dash); the charts and "Parallel axes" (`dcc.Graph`); the drawing with `set_props`; the key listener; colleagues' decisions |
| 2 | the rows of the table: a JavaScript datasource given to Dash AG Grid (`b_rows.js`) |
| 2 | a decision that shows before the server has it, which Dash does not document (`b_decisions.js`, and 35 lines of `c_explorer.js`) |

No feature is left out. "Parallel axes" follows 0.25 s after a gesture, to not slow the drag.

**Lines of code.** Python 543, JavaScript 596, CSS 171, shell 8. Of the JavaScript, second level: `b_rows.js` 30, `b_decisions.js` 89, and the 35 lines above.

**Measures.** A drag of 3 s, three times, in Chromium without a graphics card, on a busy machine: changes of a chart per second, and median delay behind the hand.

| | 5,000 runs | 50,000 runs |
| --- | --- | --- |
| this app | 14.3 / s, 77 ms | 10.3 / s, 124 ms |
| one callback, from the sliders to the figures | 20.3 / s, 1109 ms | 12.0 / s, 1202 ms |
| a chain of callbacks | 3.3 / s, 1135 ms | 2.0 / s, 628 ms |
| this app, without `plotGlPixelRatio: 1` | 13.0 / s, 85 ms | 8.0 / s, 198 ms |

- Dash runs a callback for each step of the slider, and the charts fall 1 s behind the hand.
- `plotGlPixelRatio: 1` draws the points at the resolution of the screen; Plotly uses twice this.
- The table with `getRowsRequest` and `getRowsResponse` is about as fast (a sort of 50,000 runs: 62 ms, and 52 ms with the datasource), but fails: after a filter that shows no run, it can stay empty for ever.

**Other limits.** Plotly.js 4.4: while a shape sized in pixels shows, a rectangle that the user draws gets wrong coordinates, so the marks of the current and pointed runs are annotations. The handles of `dcc.RangeSlider` are named "Minimum" and "Maximum", and nothing changes it.

**A reload** gives filters at their limits (or those of the link), no current run and no "Undo". Saved decisions stay; one not sent yet is lost.

**What does not meet the text.** On that machine the charts are more than 0.1 s behind the hand with 50,000 runs, and for the slowest steps with 5,000 (176 ms for the slowest 5 %).

**Pages followed** (dash.plotly.com): Clientside Callbacks, Performance, WebSocket Callbacks, Shared Storage, Server Backends, Advanced Callbacks, External Resources, dcc.Graph, dcc.RangeSlider; of Dash AG Grid, Infinite Row Model, JavaScript and Dash AG Grid, Scrolling Performance.
