# Roadmap

## Goal

Make ComposeUI the first choice to turn a Python analysis into an app that people use. A
developer starts with a few lines of code and a dataframe, shares the result, and grows it into
a structured application without a rewrite. The same app runs on the web, on the desktop (Qt),
and in the terminal (Textual).

An app is ready when a developer can:

1. **Start fast.** Build a dashboard from an analysis in a few dozen lines: filters, a table,
   charts, metrics, uploads and downloads.
2. **Stay responsive.** Recompute only what an input changes, in the background, with shared
   data and cached results.
3. **Reuse existing code.** Show the analysis' dataframes, NumPy arrays and Matplotlib figures.
4. **Grow without a rewrite.** Move a panel into a view class, add pages, dialogs, a SQLite
   model and saved studies, with the same objects.
5. **Share it safely.** Deploy the app in a container, with users, access control, and sessions
   that survive a restart.

What sets ComposeUI apart:

- **Reactive, not rerun.** An app is built once per session. An input updates only the views
  that depend on it.
- **Typed.** Views are `attrs` classes, and type checkers see the whole app.
- **Testable without a browser.** Tests drive the app's views and signals directly.
- **One app, three backends.** The same code runs in a browser, as a desktop app, and in a
  terminal.
- **Saved work.** A study saves the views' state and the app's data, and opens it again.

ComposeUI is pre-alpha. The [user guide](docs/user-guide.md), the
[widget pages](docs/widgets.md) and the [technical guide](docs/technical-guide.md) describe
what exists. This file holds only the work that is left.

## Principles

1. **One application model.** A helper builds ordinary views and signals. Do not add a second
   state store or execution engine.
2. **Built once, then reactive.** A short API must not hide a rerun of the whole script.
3. **Optional dependencies.** Integrations go in extras. `composeui.core` imports no backend.
   Dataframes go through Narwhals, so the app chooses its dataframe library.
4. **The same widgets on each backend.** Inputs, tables, layouts, navigation and the basic
   charts have a renderer and tests on Qt, Textual and the web. A visualization that needs a
   graphics toolkit, such as a map or a 3D view, names the backends that it supports, and the
   widget catalog shows them. A backend that cannot show a view logs a warning.
5. **The core computes, the backends draw.** Bins, quartiles, stacks, layouts and colors are
   computed once in the core. Each backend draws simple shapes: bars, lines, points, text.
6. **Clear data ownership.** Keep view state, session data, shared data and lasting records
   apart. A signed session cookie is not a user identity.
7. **Presentation by role, not by style.** An app says what a text or a field is: a title, a
   caption, a short field. Each backend maps the role to its own look. A color that encodes data,
   such as a color scale, is data, not style.
8. **Add from real needs.** Add a helper when two apps repeat the same code, and an
   integration when a real user needs it.
9. **Measure before claiming speed.** Compare equivalent workloads, with the other frameworks'
   caching on.

## How to read this roadmap

- **Each item says what, not how.** Design it when the work starts.
- **Each item has a horizon:**
  - **Now:** the dashboards slice, from an analysis to a shared dashboard.
  - **Next:** scientific and desktop apps.
  - **Later:** apps for a team, and a stable API.
  - **When needed:** waits for an app or a user that asks for it.
  - **To research:** no design is agreed yet.
- **Delete an item when it lands.** The code, the docs, `CHANGELOG.md` and `git log` record
  what is done.
- **Each horizon ships as 0.x releases.** A release's changelog says what users can now build.

The order of the work for **Now**:

1. The charts: check the HTML, then the new charts.
2. Deployment in a container.

## Data and dashboards

- **Cached query results** (Now). Results kept by their parameters, with an expiry, a size limit
  and a refresh. A recipe in the user guide reads a SQL query into a table and a chart, and keeps
  the user's work when the query fails.
- **Checks on whole columns** (Next). `fill_from_frame` and the CSV import check the common
  validators of a row class, such as `ge`, `le` and `in_`, and its dates, in the frame's library,
  not in Python for each row. Done when the Uber CSV imports in about 2 s, against 8.5 s.
- **Matplotlib figures** (Now). A figure view that redraws when the app changes the figure: an
  interactive canvas on Qt, an image on the web and Textual. The earthquake analysis example
  (`earthquakes/analysis_app.py`) shows a figure as an image today: use this view there in the
  same change.
- **A NumPy table source** (Next). Arrays sorted and filtered with NumPy alone, tested against
  the other sources.
- **NumPy arrays in SQLite** (Next). A column that stores an array with its type and shape.
- **Undo and redo** (Next). Undo the model's changes, one step per transaction, as commands.
- **Full-text search in large tables** (When needed). SQLite's FTS5 as an option per table, if a
  measure shows that the current search is too slow.
- **A source that queries a database server** (When needed). Sorting and filtering on the server,
  for a table too large to load. DuckDB is a candidate.

The SQLite model is complete otherwise: do not rebuild it.

## Long computations

What an app needs to follow work that runs outside it, such as a solver or a cluster's job.

- **Following a log file** (Next). A file that another program writes, read as it grows into a
  `ConsoleView`, with bounded memory. For a solver that writes its own log, not its output.
- **Programs that outlive the app** (To research). A `Job.run_program` variant whose program
  keeps running after the app closes, found again by its stored identity when the study opens.
  Only if a local-solver app, such as Code_Aster Studio, needs it.
- **Memory shared by the processes of `Job.call_in_process`** (When needed). On Linux, one process
  that imports the computation's module once, then forks for each job. Ten jobs with NumPy took
  53 MB instead of 192 MB in a prototype. First find how a library that starts threads as it is
  imported, such as Polars, behaves in the fork.

## An LLM assistant

What an app needs so that the user talks to an LLM, and the LLM acts on the views that the user
sees. `composeui.core` depends on no LLM library: the app connects the model that it chooses.

- **A chat view** (Next). The messages of the user and of the assistant, in Markdown, with a
  field to write the next one at the bottom, on the three backends. Its signal gives the text that
  the user sends.
- **Replies shown as they arrive** (Next). The text of a reply grows in its message while the
  model writes it, with a Stop button. The web shows the parts sooner than its 2 s poll does.
- **The app's functions as the LLM's tools** (To research). Functions that the app lists, typed,
  with a schema taken from their signature. A tool runs on the main thread, and its result goes
  back to the job that talks to the model.
- **The state of the views for the LLM** (To research). A short description of what the views
  show, made from the saved state. A large table gives its columns, its row count and the
  selection, not its rows.
- **Actions shown in the chat** (Next). Each tool call shows as a step of the reply, such as
  "Diameter: 20 → 30", and the view that it changed is marked for a moment.
- **Confirming an action** (Next). A tool that the app marks as one to confirm asks the user
  first. The LLM gets only the tools that the app lists, as the text that it reads, such as a
  cell, can hold instructions.
- **The user and the assistant at the same time** (To research). What happens when the user
  changes a field while the assistant acts: the views locked during a reply, or the assistant
  reading the state again before each tool.
- **An example with an assistant** (Next). An app whose assistant fills fields and starts a
  computation, with Claude, and tests that replay a fixed list of tool calls without a model.

## Widgets

- **Interactive drawings** (When needed). Picking, dragging and editing the shapes of a
  `DrawingView`.
- **Saving a drawing as an image** (When needed). A report's image of a `DrawingView`, with a
  title that names the file and shows in the image, as a chart's does.
- **A table's category column filtered as a choice of its values** (Now). A check list of the
  column's values in the filter bar, on `MultiValuesMixin`.
- **Highlighted code in Markdown** (Now). Code blocks of a `MarkdownView` highlighted by
  Pygments, on the web and Qt. In the same change, add the code of the analysis to the report of
  the earthquake analysis example (`earthquakes/analysis_app.py`).
- **Context menus** (Next). On tree nodes and the rows of a large table, built from `Menu`,
  with keyboard access, as a table's `row_menu` does.
- **Commands** (Next). One action, with its text, shortcut and enabled state, shared by a
  button, a menu entry and a toolbar entry.
- **A wizard** (Next). Steps with Back, Continue, Finish, Cancel and Help, each step checked
  before the next, steps skipped by the answers.
- **Tabs that the user adds and closes** (Next). A tab per record, the app deciding what a close
  means.
- **Entries** (Next). A row with a title, a description, an icon, a badge and its actions, alone
  or in a list, such as recent files.
- **Optional fields and durations** (Next). A field enabled by a check box beside it, whose value
  is `None` while unchecked, and a duration field that reads "1d 2h 30m".
- **A password field** (Next). A field that hides the text typed, for a token, a key or a
  password, with a button that shows it. Its text is never saved with the state.
- **Time and date-time fields** (Next). A field for a time of day, and one for a date with its
  time, beside `DateInputView`, to filter logs or results by instant.
- **Field widths and a compact density** (Next). Widths that follow a field's kind, and a
  compact look for apps with many fields.
- **Nested routes** (Next). A router inside a page, with addresses such as `/results/42/tables`.
- **A Python console** (Next). For apps that offer scripting. It runs on Qt and Textual only,
  never on the web.
- **An app's own renderers** (Next). A public way to register a renderer.
- **Catalogs of a library** (Next). A package of views adds its translation catalogs, after the
  app's and before ComposeUI's, so that the app's own translation wins. `composeui translations`
  checks the library's text too.
- **A folder browser** (Next). The files of a folder, with their size and date, that the user
  opens or downloads. For a run's results.
- **A tree's children read on demand** (When needed). A `TreeNode` that says it has children not
  read yet: it shows its arrow, and the app reads them when the user expands it. For a remote
  folder or a slow database. The tree's search finds only the nodes already read.
- **A workflow diagram** (When needed). Steps joined by arrows, a click starting a step.
- **More for a package's widget** (When needed). A package's own web renderer adds scripts and
  stylesheets to the page, its tests use the drivers of `tests/contracts/`, a script draws the cells
  of a table, and the app allows what a script needs beyond the page's security policy.
- **Help pages in Markdown** (To research). Folding sections, notes and keys that work on the
  three backends.

## Tables

- **Moving rows** (Next). Move up and Move down in small tables, by keys or commands, and by drag
  and drop on Qt.
- **A large table that follows its new rows** (Next). An option for a table that fills while a
  study runs: at the bottom, it scrolls to each new row; scrolled up, it stays where the user reads,
  as a console does. For rows added at the end without a sort, on the three backends.
- **Editing cells of a large table** (When needed).
- **A column whose text wraps** (When needed). An option of `Column`, such as `wraps=True`, that
  shows a cell's whole text over lines, not cut with "…", on the three backends. Small tables
  only: the rows of a large table keep one height, which its scrolling needs.
- **A lasting row order in a large table** (When needed). Reuse
  [composeui-table](https://github.com/ehmoussi/composeui-table) after checking it.

## Charts

- **Evaluate [`textual-plot`](https://github.com/davidfokkema/textual-plot)** (Now). Zoom and pan
  on Textual, if it matches `textual-plotext`'s charts and keeps Python 3.9 support.
- **Vega-Lite figures on the web** (Now). A view that shows an app's Vega-Lite figure, such as
  an Altair chart, for what `ChartView` doesn't draw yet. Qt and Textual don't render it: the
  app picks what shows instead with `renders()`.
- **Error bars and bands** (Next). Bounds for each point, as bars or as a band.
- **Marker shapes and point labels** (Next). Shapes so that charts read without color, and
  labels taken from the data.
- **Points over categories** (Next). Point series beside bars, shifted as bars are.
- **Box plots** (Next). Statistics computed in the core or given by the app.
- **Movable and slanted reference lines** (Next). A line the user drags, kept in step with a
  field, and fixed lines through the origin, such as the Morris method's.
- **Contours** (Next). Lines of equal value over a heatmap.
- **Parallel coordinates** (Next). Ranges on each axis that pick the samples shown.
- **Linked charts and a scatter plot matrix** (Next). Charts that zoom together, on
  `region` and `region_changed`, and a helper that builds a matrix of them.
- **Timelines** (Next). Intervals on a time axis, one row per category.
- **Points added to a series** (Now). The web sends the browser only the points added at the
  end of a series, or the points that a moving window adds and removes, for live data such as a
  solver's residual. The web also sends only the values that fill the gaps of a series, for a
  parameter study, whose points all have their x from the start. The page gets the whole chart
  again when it doesn't have the version that the change starts from. A series with only gaps
  counts as whole numbers: its first value with decimals must no longer draw the chart again.
- **Full resolution on zoom** (Next). The web fetches the points of the range shown (`region`), for
  long lines.
- **A limit on the points sent** (Later). An app sets the most points that the web sends of dots, or
  of a line whose x turn back, and the chart says how many it shows of them all. The default stays
  every point.

## Maps

Not on Textual. On the web, the deck.gl file that the page already loads has the layers that
these items need.

- **Opacity of a map's points** (Next). The app sets the opacity of the points: today it is the
  same on every map, so a value's color on the map is paler than in its legend.
- **A world map centered on the Pacific** (Next). When the points cover almost every longitude,
  the largest gap that the fit removes can fall anywhere. The 5,000 strongest earthquakes of
  2025 center on longitude 33°, and the Pacific Ring of Fire splits between both edges. The app
  picks the longitude where the map cuts.
- **Picking points** (Now). A click on a point emits that point, not only its coordinates. The
  points selected show on the map, so that a map and a table can share one selection.
- **A map updated in place** (Now). On the web, new points replace the old ones in the map shown,
  which keeps its tiles. Today, each change builds the map again.
- **Areas colored by value** (Next). Regions read from GeoJSON, such as towns or plots of land,
  with a color scale, a text on hover and a click.
- **Points grouped in cells** (Next). Hexagons or a density map, for more points than a map can
  show one by one. The core computes the cells. The Uber example then shows all its pickups, not
  a sample of 10,000.
- **Lines** (Next). Paths such as GPS tracks, networks or delivery rounds, colored by value.
- **Other tile servers** (Next). The app gives the address of its tiles and their attribution,
  for a company's own server or a network without internet access.
- **A map without tiles** (Next). The coasts and borders of the countries, from a small GeoJSON
  file that ComposeUI ships, drawn under the points with no network request. For screenshots,
  tests, and apps that run without internet access, where `tiles=False` shows only the points.
  It draws GeoJSON as "Areas colored by value" does, and comes after it.
- **Very large sets of points** (When needed). The web sends the coordinates as binary data, not
  JSON. First measure from how many points it helps, and what Qt can draw.

## Meshes

Not on Textual.

- **Groups of a dataset of blocks** (Next). `Mesh.from_vtk` of a `vtkMultiBlockDataSet` or a
  `vtkPartitionedDataSetCollection`, as ParaView's readers of MED and Exodus files make one: each
  block, a group of the file, becomes a group of the mesh, and the blocks share their points.
- **The mesh as it is beside its deformation** (Later). With `deformation`, the edges of the
  mesh before it moves, in grey, as ParaView's reference outline: the user sees how far each
  part moved.
- **A deformation scale that the view picks** (Later). A scale that makes the largest
  displacement a share of the mesh's size, such as a tenth, as a solver's viewer offers: the app
  then needs no scale of its own for each result.
- **A fit on the cells' outline** (Later). The fit takes the box of the cells drawn, along x, y
  and z: a part askew to the axes, or round, leaves a margin where the box's corners pass it.
  The server projects the points drawn instead, and sends the outline that the page fits at its
  width, as it sends the box's corners today.
- **A replaced mesh freed at once on the web** (Later). The web's mesh view keeps the last
  mesh's coloring, surface and fit until it draws its fragment again: a view on a page not
  shown keeps the old mesh beside the new one. Emptying the three when `mesh` changes frees it
  at once; measure first with a large mesh on a hidden page.

## Geometry

- **Geometry files** (Next). A CAD file, such as STEP or IGES, with a tree of its parts, picked
  faces and measurements. [cad-3d-viewer](https://github.com/tegos/cad-3d-viewer) is the model.

## The web page

- **Check the HTML** (Now, with the charts). The rendered HTML checked against the scripts and
  the page's policy, as `make js-check` checks the scripts' types.
- **Links that keep the state** (Now). Other fields than the router's query, such as a table's
  filters, go in the page's address, so a copied link opens the same view.
- **A warning when the tab closes** (Next). The browser's "Leave site?" prompt while the study
  has unsaved changes, but not on Save or the app's own reloads, nor when one of two tabs that
  share a session closes. First measure what the flag costs per request.
- **Push from the server** (When needed). Server-Sent Events or websockets, if polling
  `/_composeui/jobs` is not enough: changes shown sooner than a `DisplayDelay` allows (0.02 s at
  least), or than the 2 s of a page that follows other sessions, or too many polls for the server.
- **htmx 4** (Next). The page moves to htmx 4, which swaps the fragments of one answer together:
  1,000 out-of-band fragments take 80 ms, against 270 ms with htmx 2 patched (see
  [Requests and updates](docs/technical-guide/web-backend.md#requests-and-updates)). htmx 4 cleans
  up only the elements that htmx acts on: a table of 2,700 elements, of which 90 post, is swapped
  in 5 ms, against 25 ms with htmx 2. The post numbers and the order of the answers move from XHR
  to `fetch`: `page.js` holds an answer back in the request's `onload`, and reads its `progress`
  events. So do the page's reports of the lost answers and of the failed posts, and the dialog that
  `htmx:oobErrorNoTarget` adds. The events and the settings change names, error answers swap, and a
  swap settles after 1 ms by default: it must still settle at once, else a click on a new fragment
  can be lost. Remove the four patches of htmx 2 then. The one of a new element's look stays
  useless only while a swap settles at once. The one that sends each click at once needs its
  equivalent: htmx 4 must not hold a click behind the one before it. Check that a swap keeps a text
  all selected in the focused field, as the fourth does.

## Deployment and users

- **A container** (Now). A Dockerfile, the port from `PORT`, a `/health` route, settings from
  environment variables, documented logs, and a clean shutdown on SIGTERM. The docs list what
  any platform must give the app. `/health` builds no session: a probe that reads `/` without a
  cookie keeps one at each request, until `session_ttl`.
- **Idle sessions that wake without a reload** (Next). A session that `session_idle` saved comes
  back as it was: the page's next click works, and the text being typed is kept. A session that
  can't be kept this way, or that a restart woke, reloads its page as today.
- **A warning before the session ends** (Next). A notice a few minutes before `session_ttl` ends
  the session, with a button that keeps it, and Save when the study has unsaved changes. The tabs
  of a browser share the session: the notice counts the time left from the last request of any
  of them.
- **Sessions that survive a crash** (Later). `session_folder` keeps them across a restart, and
  the idle ones across a crash: a copy of each session in memory at intervals, with its uploads
  kept while a copy names them and one writer for its last use.
- **Users' recipes** (Later). A SAML2 recipe, one for Cloudflare Tunnel with Cloudflare
  Access, and the recipes of the login proxies run in containers.
- **Signed identity headers** (When needed). Check the token that Cloudflare Access, Google's
  IAP or AWS's load balancer signs, for an app that something other than the proxy can reach.
- **A login without a proxy** (When needed). An OIDC login of the server, which fills
  `MainView.user`, for an app deployed alone. With HTTPS in the server, and a `Secure`
  cookie.
- **Access control** (Later). An authorization hook that the server enforces for pages, actions
  and downloads.
- **Several processes** (Later). Sticky sessions in nginx. They also keep a tab on one version
  during a rolling upgrade: a page that reaches a server of another version can reload.
- **Framing and per-user limits** (Later). The sites allowed to frame the app, and a share of
  the disk per user.
- **One timer thread for passing messages** (When needed). A message that clears by itself
  waits in the timer that repeating tasks share, not in a thread of its own. The web then holds
  no thread per session that shows a message. First measure what these threads cost with many
  sessions.
- **Hosts without a lasting process** (To research). Sessions kept outside the process, so
  that a host such as Vercel can serve any request from any instance.

## Desktop

- **Packaged apps** (Next). A tested PyInstaller recipe for Qt, built and started in CI on
  Linux, Windows and macOS, and a section on Textual apps installed as commands.
  Make `Job.call_in_process` work there: today it raises `RuntimeError`, as a packaged app has no
  Python to start.
- **A desktop web backend** (Next). The web renderers in a native window through pywebview,
  with a local server that only the window can reach.
- **Recent folders** (Next). The picker of the server's files opens at the last folder, with a
  short history inside the allowed roots.
- **Save in the unsaved-changes question** (Next). Save, Discard and Cancel before New, Open
  and Exit, on Qt and Textual. Save goes through the file picker when the study has no file, and
  the action goes on only once the file is written: a canceled picker cancels the action.
- **Save in the web's unsaved-changes question** (When needed). The page downloads the study,
  then runs New or Open: the dialog's htmx answer can't start a download.
- **Reload keeps the widgets' state** (Next). Scroll positions, column widths and focus survive
  a reload on Qt. First, measure the memory that each reload keeps.
- **Textual reload in place** (When needed). After the Qt reload keeps its widgets' state.
- **Stopping a program's children on Windows** (Later). `Job.run_program` and
  `Job.call_in_process` stop only the process that they started: the programs that this one
  started go on. A Windows job object stops
  them all.
- **PyQt6** (When needed). When an existing PyQt6 app wants to use ComposeUI.

## Testing

- **Testing an app as it renders** (Next). Helpers that find a control by role and name, check
  that it is shown and enabled, and act on it, on each backend.

## Examples

- **Rework the examples** (Now, then Next). Believable apps on one realistic dataset, in the order
  of the goal:
  1. A first dashboard from a Parquet file (exists: the earthquakes dashboard).
  2. The data explorer, a user's own file (exists).
  3. The same dashboard, grown into view classes, pages and a saved study (exists: the earthquake
     application).
  4. A scientific workbench: parameters, a background computation, results and a report (exists:
     the heat sink study).
  5. A shared internal tool: login, records, permissions (Later).
- **Notebooks** (When needed). Start with launching an app from a notebook cell.

These apps are also the reference apps: the work of each horizon is checked against them.

## Budgets

Measured by [`benchmarks/`](benchmarks/README.md), on native Linux:

- An hour move in the SQLite Uber example: less than 500 ms on the web.
- The Uber CSV loads in less than 10 s.
- A live dashboard of 8 charts of 1,000 points each, 20 metrics and a table of 10,000 rows:
  at least 10 updates a second on the web, with one session. Measure 4 sessions too. The
  benchmark is still to add.

Add regression thresholds to CI only once there are real users, and only where results are
reproducible.

## Known problems

- **SQLite moves miss the budget with 4 sessions at once.** In the SQLite Uber example on the
  web, a move takes 0.40 s with one session and 0.53 s with 4 at once, at the median. Loads no
  longer slow down: the sessions share one database, and 4 load in 9.6 s, as one does
  ([a shared database](benchmarks/README.md#a-shared-database)).
- **Keys lag above a table of 600 to 1,200 rows.** On the web, when each key typed in a one-line
  field redraws a table of about this size, the keys show 0.2 to 0.25 s late, and the table no
  sooner than with a pause of 300 ms. Above, an answer takes more than 100 ms, and the field waits
  for that pause ([a text field's
  posts](docs/technical-guide/web-scripts.md#listeners-tables-and-types)).
- **A slider's drag stops when its section is redrawn.** On the web, when an answer redraws the
  view around a slider while the user drags its handle, the handle stops following the pointer
  until the user presses it again. The last value reached before is kept. A fix would hold the
  answer until the user releases the handle.
- **A silent network shows no notice.** On the web, when the network stops but the connection stays
  open, the browser can report no failure for a long time. The page then waits for the answer to a
  click without saying so. It can't tell a silent network from a slow callback, which also delays
  the answer.

## Stable release (Later)

A stable API, with a deprecation policy, maintained packaging recipes, and fixtures that open
studies and sessions from older versions through `state_version` and `migrate_state`. Clean
installs are checked on each supported Python and extra.
