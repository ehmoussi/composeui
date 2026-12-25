# Campaign explorer: FastAPI and React

**Design.** FastAPI 0.168.4 packs the runs, reads the curves, keeps the decisions, and serves the built page. React 19.3.1 with shadcn/ui on Base UI does the rest: a reducer for the page's own state, a store of mine for the decisions, React Compiler for the memoization.

**Filters, counts, sort and CSV run in the browser**, for both sizes. The runs come once, as 16-bit integers (38 kB for 5,000 runs, 320 kB for 50,000, gzipped), so comparisons are exact.

| Gesture | What is sent |
| --- | --- |
| Filter, selection, sort, scroll, reset | nothing |
| Point at a run, click a row, ↓, ↑ | the `GET` of its curve, about 1 kB, the first time (4 at once; not for runs that the pointer has left) |
| K, R, U, Undo, Redo | a WebSocket message of about 150 bytes |
| Another campaign | its runs, the first time, as soon as the list opens |

**Decisions** show before the server has them, as React documents for `useOptimistic`; I wrote the store because "Undo" and lost connections need an ordered queue. The page numbers its changes, and the server applies each number once, in order, in SQLite. "Undo" restores a decision only if the run still has the stamp of the step. "Redo" always applies: the last decision wins.

**A colleague's decision** arrives by the same WebSocket, 10 messages a second at most. The server writes every 2 s at least; after 4.5 s of silence the page says that the connection is lost, connects again, and sends what is not confirmed. After a change of campaign, the connection of the former one closes once the server has confirmed everything.

**Processes: one**, as FastAPI's WebSockets page says for connections kept in memory. 50 connections with 5 decisions a second each took 7 % of a core and 70 MB.

**Levels.** *1:* the buttons, the select, the sliders (I added the names of the handles); the histograms and "Warm-up" in shadcn/ui's Chart (Recharts); the table, shadcn/ui's `<Table />` on TanStack Table, with TanStack Virtual as its guide shows. The keys on the rows are my code. *2:* the two charts of points and "Parallel axes", on ECharts: shadcn/ui names Recharts, which draws an element per mark. It took 0.6 s per change of a filter for one chart of 4,047 marks, and 6 s for 40,500, against 0.03 s. *3:* nothing.

**The table** sorts all the runs once per click, and the filters of the page then leave rows out: a drag sorts nothing again. At 50,000 runs a sort takes about 0.1 s to the screen.

**Server options** that are not at their default, in `run.sh`: `--host 0.0.0.0`, to be reached from other machines; `--timeout-keep-alive 300` (default 5 s), or the curve of the next run would pay for a new connection, a round trip more; `--timeout-graceful-shutdown 2` (default: no limit), as the open WebSockets would hold a stop; `--ws-per-message-deflate false`, as the messages are too short to gain; `--no-access-log`.

**Features:** all four. "Parallel axes" follows when the hand stops (150 ms): its lines would slow a drag down for the other charts.

**A reload** loses the filters, the current run, the steps of "Undo", and decisions that a cut network still holds. The address of a copied link gives its filters again. A restart of the server loses nothing.

**What does not meet the text, or is unclear**
- Each chart of points is three ECharts charts on one grid, so that a pointed run does not draw the 50,000 points again.
- The action `axisAreaSelect`, which shows a filter on its parallel axis, is in no page of ECharts: I found it in its source.
- If a colleague's change of a run crosses mine on the network, and I undo mine before the answer, "Undo" gives back what my page showed.

**Documentation followed.** FastAPI: Frontend, WebSockets, Lifespan Dependencies, Advanced Middleware, Deployment Concepts. React: React Compiler, `useSyncExternalStore`, `useEffectEvent`, `useOptimistic`. shadcn/ui: Vite, Chart, Data Table. Base UI: Slider. TanStack Table: Data, Row Models, Sorting, Table State, Virtualization, React Compiler. TanStack Virtual: Virtualizer. ECharts: API (events, actions, `convertToPixel`), `brush`, `scatter.large`, and the handbook's page on events.
