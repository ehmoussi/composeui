# Notes

**Design.** `main.py` (FastAPI 0.168.4, one uvicorn process) serves the built page with `app.frontend()` and a WebSocket. FastAPI has no sessions: the WebSocket that a page opens is its session, so the study is a local variable of the connection, and no identifier, store or cleanup is needed. `study.py` has the pydantic models of the messages, the checks of a study, and the loop that computes it. In `frontend/src`, `App.tsx` holds the form, `hooks/use-study.ts` the WebSocket and the state of the study, `lib/` the rules without a component. The page checks the form and draws the section, in SVG, without a request. The server checks a study at "Run" (and the ranges of the form again), because only NumPy knows how many values `linspace` and `round` leave.

**Computation.** `loop.run_in_executor` on a `ProcessPoolExecutor` that lives as long as the server (at most a process per core, started when needed). A study submits one point at a time, so its points are in order, two studies never share one, and "Stop" waits for the current point only. FastAPI's `BackgroundTasks` runs in a thread, which the GIL makes slow here; the documentation advises Celery with a broker for heavy work, which the text excludes. The processes come from a fork server that has imported the model, and share its memory. They stay after a study, and keep their memory.

**Updates.** While a study runs, the server sends the new results once a second, and the last ones at once.

**Usage statistics.** FastAPI sends none: its OpenTelemetry support exports only when `FASTAPI_OTEL_AUTO_CONFIGURE` is set.

**Table and CSV.** The page has every result, for the chart. TanStack Table sorts and pages them in the browser (10 rows a page), and the page writes the CSV file. No request is made.

**Reload.** A reload or a closed page closes the WebSocket: the current point ends, the study is lost, and the form is back at its first values. Two tabs are two sessions. If the connection drops, the page says to reload it; the study is lost then too.

**Files that a tool wrote.** `shadcn init -t vite --base base --preset nova` and `shadcn add`: `src/components/ui/*`, `src/lib/utils.ts`, `src/index.css`, `components.json`, `tsconfig*.json`, `eslint.config.js`, `.gitignore`, `.prettierignore`, all unchanged; `package.json`, `.prettierrc` (width 100), `index.html`, `src/main.tsx` and `vite.config.ts`, changed. npm wrote `package-lock.json`, and `uv pip freeze` wrote `requirements.txt`, which have the exact versions.

**Documentation followed.** FastAPI: Frontend, WebSockets, Lifespan Events, Concurrency, Background Tasks, Advanced Middleware (GZip), Run a Server Manually. React: React Compiler, `lazy`, `useReducer`, You Might Not Need an Effect. shadcn/ui: Vite, CLI, Field, Select, Progress, Chart (Recharts), Data Table (TanStack Table). Base UI: Select.

**Hard or missing.**

- FastAPI does not validate the messages of a WebSocket nor put them in its OpenAPI schema: a `TypeAdapter` does the first, and `lib/study.ts` repeats their types by hand.
- The ranges of the form are written twice, in TypeScript and in Python.
- The documentation of FastAPI has no page on computing in processes.
- The chart component of shadcn/ui shows every curve in its tooltip, and its theme has five greys: the tooltip of the nearest point and the colors of the curves are in `results-chart.tsx`.
- Some refusals have pydantic's words, such as "First values: Input should be greater than or equal to 2".

**What does not meet the text.** The given `acceptance.py` fails at random on the drop-down lists (3 or 4 checks a run), with each failure a click on a wrong element: Base UI opens a list a frame (about 15 ms) after the press, and the test looks for the choice sooner, then takes another element with the same text, such as the value that the closed list shows. The native select of shadcn/ui would not have this. With 100 curves or more, the legend scrolls and the chart is hard to read.
