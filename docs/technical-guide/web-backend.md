# Design of the web backend

This page explains how `composeui.webcore` handles requests, updates the browser, and manages
sessions. The user guide's
[The web backend](../user-guide/web-backend.md) page covers what users see, and
[Deploying](../deploying.md) how to serve the app.

For uploads, downloads, and streaming, see [File transfers on the web](web-file-transfers.md).

## The web backend

The web backend renders HTML on the server and updates the page with htmx.

- **The id is the rendered object.** The web has no live widget between two requests. A web
  renderer's rendered object is the id of its HTML fragment, `cui-{number}-{role}` (see
  [Widget ids](#widget-ids)).
- **One main view per session.** Each browser session has its own main view, in a `WebSession`
  (`session.py`). `WebApplication.connect` records each connection, and connects it again on the
  main view of each new session.
- **Events go in, fragments come out.** An event goes to the server. The response sends back
  the fragments that the event changed, and htmx swaps them into the page.

## A button click on the web

This is the click of [A button click](architecture.md#a-button-click) on the web, step by step:

![The browser posts the click. The middleware checks it. The route gives it to the session, which dispatches it to the button's renderer under its lock. The callback changes the label, which marks the label's renderer dirty. The session renders the dirty fragments, and htmx swaps them into the page.](../images/web-click.svg)

1. **The browser posts the event.** The button's fragment (`WebButtonRenderer.to_html`) has
   `hx-post="/_composeui/widget/{id}"` and `hx-vals` with `event=click`. Its `hx-swap="none"`
   tells htmx not to swap the button with the response.
2. **The middleware checks the request.** `create_starlette_app` in `webapplication.py` adds
   the middleware. `SecurityHeadersMiddleware` (`headers.py`) adds the security headers to
   every response. `HostCheckMiddleware` (`hosts.py`) refuses a request whose `Host` names
   another server than `localhost`, an IP address, or a name of `allowed_hosts` (DNS
   rebinding). It lets every IP address through: the attack needs a name that the attacker's
   site owns, and points it at the server once the page is loaded. So a server opened at its
   address, on its computer or on a network, needs no list.
   `BodySizeLimitMiddleware` (`limits.py`) refuses a body that is too large.
   `SameOriginMiddleware` (`origin.py`) refuses a request from another origin.
   `StalePageMiddleware` (`stale.py`) reloads a page of an older version whose address is gone
   (see [Reloaded pages](#reloaded-pages)). With `user_header`, `UserHeaderMiddleware`
   (`users.py`) refuses a request that doesn't name exactly one user (403). `_SessionMiddleware`,
   Starlette's `SessionMiddleware` with a signer of its own, reads the signed session cookie.
   `_GZipMiddleware` compresses the answers, except the files of a download, which go as they
   are, and the static files, which come compressed once (`CompressedStaticFiles`).
3. **The route finds the session.** `widget_event` (`routes.py`) gets the session from the
   cookie's id. When the session is gone, or did not serve the page, the response has
   `HX-Refresh`. The page reloads, with the cookie's session or a new one. Otherwise, the
   route calls `WebSession.handle_event` in a thread: the app's callbacks are synchronous
   code, and must not block the event loop.
4. **The session dispatches the event.** `handle_event` finds the renderer by its id in the
   session's own `renderers`, with `_acting`. An id of another session is not found. `_acting`
   refuses a widget that the page doesn't let act: disabled or hidden, such as by a job since
   the page showed it (`takes_events`). Every post that acts finds its widget with `_acting`:
   an event, a file, Open and Save. A request that only reads, such as a table's CSV, uses
   `_widget`. A widget of a page freed since raises `FreedWidgetError`: the tab reloads (see
   [Pages freed and built again](#pages-freed-and-built-again)). `_respond` takes the
   session's lock and opens `collect_dirty()`, a set of dirty renderers for this request. Then
   it calls `WebButtonRenderer.dispatch`, which refuses the click when the button is disabled.
5. **The signal runs the callback.** `dispatch` emits `clicked`. The callback sets
   `label.text = "Done"`.
6. **The label's renderer becomes dirty.** `notify_renderer`, the `on_setattr` hook of every
   view field, calls the renderer's `refresh_attribute("text", ...)`. The handler in the
   `_refresh_dispatcher` of `WebLabelRenderer` is `_mark_dirty`. It only adds the renderer to
   the dirty set: the renderer renders nothing yet.
7. **The session renders the dirty fragments.** `_respond` adds the renderers that a thread
   changed since the last response (`take_pending`) to the dirty ones. `render_dirty` calls
   `to_html(oob=True)` on each, which adds `hx-swap-oob="true"` to the root element. It drops a
   fragment that another dirty fragment contains, else htmx would swap it twice.
8. **The session adds the page's fragments.** When the event changed the main view's title,
   language, or running jobs, `_respond` adds their fragments too. When the page shown is no
   longer the page at the browser's address, `_respond` also returns the page's address. The
   session keeps the route and query of that address (`_moved_to`): so a page that a thread
   opened since the last response goes in the history too.
9. **The route responds.** `_widget_response` sends the fragments as HTML. With a new page, it
   adds `HX-Push-Url`, which puts the address in the browser's history. When the app closed
   (the Exit action), it drops the session and responds with `HX-Redirect` to `/`.
10. **htmx swaps the fragments.** htmx puts each `hx-swap-oob` fragment in place of the element
    with the same id. The label shows "Done". The button stays as it is.

When the app has [reactive methods](architecture.md#reactive-methods), they run once `dispatch`
returns, in the batch that `_respond` opens around it, and before step 7. The fields that they set
mark their renderers dirty, as in step 6, so their fragments go out in the same response.

The other routes follow the same steps. `widget_file` gives an upload to the session in place of
a form. `jobs_poll` runs no event: its response sends the changes that the threads made, with
`HX-Push-Url` when they opened another page, such as a job's `finished` callback.

## Requests and updates

- **htmx requests and responses.** The browser sends htmx requests to Starlette. Renderers build
  HTML without a template engine. `Html.format()` (`webcore/markup.py`) escapes plain strings
  and preserves fragments already marked as `Markup`, as `Markup.format()` does. It splits
  each template once and keeps it, where `Markup.format()` reads the template again with
  `string.Formatter` at each call: more than half of the rendering of a table of 200 rows. It
  escapes a plain string with markupsafe's own replacements: `escape` makes a `Markup` of it,
  and `str` a string again, which took twice as long for a short value. Do not mark user input
  as safe HTML.
- **A table's rows of plain text.** A row whose cells have no style, editor or widget, and that
  no cell spanning rows above covers, is plain text. `Html.format_each()` writes its cells in one
  step: one template, filled once for each cell's text. Cell by cell, each cell makes its own
  `Markup`, which the row's join escapes again. A table of 25 rows and 6 columns renders in
  0.63 ms rather than 0.94 ms.
- **The renderers' modules.** `webrenderer.py` holds the base `WebRenderer` and the helpers that the
  renderers share, such as `_view_html` and the icons. Each family of renderers has its module in
  `_renderers/`: `inputs.py` (text, numbers, dates), `controls.py` (check boxes, buttons, sliders),
  `choices.py` (also the tree), `content.py` (labels, images, Markdown, consoles, logs, metrics, the
  notification, the status bar), `charts.py`, `graphics.py` (maps, drawings), `tables.py`,
  `files.py` (path fields, uploads, the server's files), `forms.py`, `actions.py` (menus, toolbars),
  `dialogs.py`, `containers.py` (rows, columns, panes, lists, tabs, pages) and `navigation.py` (the
  main view, its sidebar and router). A module holds one family: split one that starts to mix two,
  whatever its length. Such a module imports `webrenderer.py`. So `renderers.py`, not
  `webrenderer.py`, maps each renderer key to its class, written out, not discovered. The base names
  no renderer at run time: it asks each one, through `is_drawn_apart` (a dialog, drawn at the end of
  the page) and `shows` (a router's or a tab's page shown). A form row's label is always a
  `WebFormLabelRenderer`, which the base only casts to. When the base must treat a renderer apart,
  add such a hook with a default, not an `isinstance` check, which would tie that renderer to the
  base's module. `changes.py` collects the renderers that a request changes (`collect_dirty`), and
  `rendertarget.py` holds a session's view tree and its lock (`RenderTarget`).
- **No code in the markup.** The page's `Content-Security-Policy` (`headers.py`) runs script
  files only, and htmx runs without `allowEval`: no inline handler, `hx-on`, `js:` value, or
  trigger filter. A renderer marks its element (`data-post-event`, `data-close-dialog`, ...) or
  triggers on a custom event (`enter-key`, `escape-key`, `activate`), and the page's scripts do
  the rest (see [The page's scripts](#the-pages-scripts)).
- **Compressed answers.** `_GZipMiddleware` compresses the pages and the fragments at gzip
  level 1, on the event loop that every session shares. On a page of 8 charts of 4,000 points,
  level 6 took 3.5 times as long, and level 1 sends 3% more bytes (20% at 1,000 points). The
  extra bytes cost only their own session; the time costs every session. The downloads aren't
  compressed (see [Downloads on the web](web-file-transfers.md#downloads-on-the-web)), and the
  static files come compressed once (see [The page's scripts](#the-pages-scripts)).
- **Hidden fragments keep their id.** A hidden fragment's root keeps its id (`hidden`
  attribute), so a later swap has a target.
- **A swapped fragment keeps its root.** A renderer shown plainly keeps the attributes of its
  root as a swap writes them, its id and its role, from its first swap (`_root_attributes`):
  a fragment swapped once, such as a form check's message, is often swapped again. Not from
  the page's render, which draws every widget once: the roots of the 934 renderers of a form of
  400 fields and controls would cost each session about 130 KiB. Kept from the first swap, they
  cost about 150 bytes for each widget swapped again, and their field 8 bytes for each renderer.
  The field is set in `__init__`. On Python 3.9, unlike 3.13, a field added after `__init__`
  makes the fields of the later renderers of its class larger, in each later session: about
  19 bytes for each renderer of that form. A hidden view, a tooltip or an enlarge button takes the
  general path, which writes the root each time.
- **Updates.** When a rendered attribute changes, the renderer can mark itself dirty.
  `collect_dirty` records dirty renderers during a request or a handover from a worker thread.
  `render_dirty` returns out-of-band (OOB) swaps for their fragments that are in the page,
  even if they are hidden. It omits a fragment if another swap already includes it. It looks
  for the other fragments' ids only in a fragment with an `id="` besides its own.
  `hx-swap="none"` prevents the normal swap, but an OOB swap can still replace the sender.
  A text field handles a user edit inside `stop_refresh()` to avoid replacing the field while
  the user types. If the user leaves a numeric field with text that does not parse, the
  renderer marks the field dirty so the response restores the view's value.
- **What the page shows.** The session records the language, the title and the jobs' poller as
  the page last got them (`_page_parts`), and the page's address (`_address`). Each answer
  sends those that changed since: an event's, a jobs poll's and a widget's fragment's alike.
  Code can change them between two requests, such as a job's callback, or in a request whose
  answer is a file, such as Save's action. A comparison with the state at the request's start
  would miss those changes. `test_a_page_shows_what_its_request_changed_whatever_the_route`
  follows the answer of each route that acts, as htmx does.
- **A swap that settles at once.** htmx 2 inserts a fragment, then settles the swap 20 ms later by
  default: only then does it bind the fragment's `hx-post` and give it its own `class` and
  `style`. A click or a key in between was lost. `defaultSettleDelay` is 0 in `htmx-config`
  (`page.py`), so the swap settles in the task that inserts the fragment, and no event of the
  user's comes in between. The page's `MutationObserver` runs after that task, on a fragment
  that is bound and has its own attributes. CSS can't animate a fragment from the old one's
  classes to its own: the two change in one task. htmx focuses an `autofocus` button of a dialog
  as the swap settles, before `page.js` opens the dialog. The browser then computes the closed
  dialog's style, from which daisyUI would zoom its box in: the stylesheet opens the box without
  a transition.
- **htmx patched for many out-of-band swaps.** htmx 2, up to 2.0.11 at least, fires
  `htmx:oobAfterSwap` after each out-of-band swap on every element that the answer swapped so
  far: an answer of K fragments fires K²/2 events. An answer that changes 1,000 labels took
  4.7 s in the browser, and a page whose labels changed 5 times a second fell to one update
  every 3 s: each late answer carried more labels. `make web-deps` patches `htmx.min.js` so that
  a swap fires the event only on the elements that it adds: the 1,000 labels take 0.15 s. The
  patch changes the event. An element gets it once, with the details of its own swap. A swap
  that adds no element, such as `innerHTML`, `beforeend` or `delete`, fires none: htmx fired it
  on the elements swapped before, and on the element of the request. No script of the page
  listens to it. A script that must know of each out-of-band swap listens to
  `htmx:oobBeforeSwap`, which htmx fires once per swap. htmx 4 has no such event: drop the
  patch with it.
- **Changes from threads.** `call_on_main_thread` runs its callback under the session's lock,
  and keeps what it changed in the session's `pending`. They are sent with the next event's
  response or fetch (a full page drops them). While the main view's jobs run, the page's
  `cui-jobs` poller fetches `/_composeui/jobs` every `JOBS_POLL_MS`, which brings them. The
  server pushes nothing, so an idle page sends nothing, unless it follows other sessions (below).
  A response whose event starts or ends the jobs swaps the poller in, as it does the page's
  marker.
- **Other sessions' changes.** A session whose model holds a `shared` database that sessions
  write to follows the other sessions' writes (`Jobs.follows_others`). A write only counts
  itself, per table, in the shared store: it calls no code of another session, and takes no
  other session's lock, so its cost doesn't grow with the sessions. Each session compares the
  counts with those it saw, under its own lock, at each event (`_respond`), poll and full page
  (`_catch_up`), and emits the `changed` of each table that moved, once. It does so in a batch
  of its own, before the event's, so that a
  [study](../user-guide/core-concepts.md#studies) without unsaved changes stays so
  (`Jobs._keep_saved`). This reads the whole study twice, but only when a callback changes a field
  of the study (see ["View state"](architecture.md#view-state)). A `SourceTableView` that shows
  the other session's rows changes none, nor does a `LabelView`'s text. New `rows` of a
  `TableView`, or new `series` of a chart, do. Qt and Textual do the same on a timer of
  `FOLLOW_SECONDS`. While no job runs and no task repeats, its poller fetches
  `/_composeui/jobs?follow` every `FOLLOW_POLL_MS` (`follows_only`). This fetch isn't
  the user's. It takes the session with `SessionStore.peek`, which neither wakes a session on disk
  nor counts as a use, and counts a use (`visit`) only if `MainView.keeps_live` says so. Without
  its session in memory, or for a page of an older session, the answer replaces the poller with a
  notice that asks nothing (`follow_stopped_response`): the session went to disk or ended without
  the user, who would otherwise trust a page that no longer changes. Its link reloads the page,
  and the next click opens the session as any other request does. The notice is in the server's
  language, not the session's: no session answers it. These fetches stay out of uvicorn's access
  log (`_is_logged`), as a `--reload` server's pages' asks do.
- **A poll, not a push.** Server-Sent Events or a websocket would keep a connection open in
  every tab. Over HTTP/1.1, which uvicorn serves, a browser opens at most 6 connections to a
  server, for all its tabs together. An open connection would also keep its session from going
  idle, and need heartbeats through proxies that buffer or close long answers.
- **Repeating tasks.** Between two runs of a task with `every`, no job runs. One thread of the
  process (`_Timer` in `core/jobs.py`) keeps the next runs of every session in a heap, by the
  time they are due, and posts each one to its session. The post runs in a short thread of its
  own, as it waits for the session's lock, which a long request can hold: the other sessions'
  runs don't wait behind it. While a task only waits, the poller fetches once each `every`
  (`jobs_poll_delay`), not every `JOBS_POLL_MS`. A session that only waits for a task's next
  run can hibernate: the timer isn't in its saved state, but waking opens the study again,
  which emits `loaded`, and the app's callback starts the task again. A session that ends or
  hibernates leaves its next run in the timer: the run's post finds the session ended
  (`has_ended`) and starts nothing.
- **Choices of several values.** Each box of a check list posts its key and its state, not a
  flip, and the check-all box posts its state too. A post that arrives twice leaves the same
  choice, and a click on a stale page does what the page showed. The user's change swaps only
  the parts that it changes: the check-all box, the list, and a multi-combobox's summary. It
  never swaps the box clicked or the search field, which keep the focus. A post that changes
  nothing, such as one of a stale page, swaps all three back as the view is. The check-all box
  shows partly checked through `tables.js`, which reads `data-indeterminate`.
- **A drop-down list for one choice with a search.** With `has_search`, a combobox is a daisyUI
  dropdown, not a `<select>`, whose list a browser can't filter or change while it is open. Each
  choice is a button that posts its key as the `<select>` does (`change`). The server filters the
  choices, and sends at most `max_shown` of them: the page never holds a list of thousands. A search
  swaps only the list, and a pick the list and the summary, never the search field, which keeps the
  focus and the text being typed. A pick closes the dropdown (`data-close-dropdown`). Enter in the
  search field posts its text (`pick`), and the server picks the current choice if the text finds
  it, else the first one. The page doesn't choose: until the answer to the last keys, it shows the
  choices of an older text. The answer closes the list, unless the text finds nothing. The page
  posts `opened` as the focus comes into the dropdown from outside. An app's change of the choices
  or of the choice, such as in the callback of `opened`, swaps the list and the summary only. A new
  search field would come empty, without the first keys that the user typed while the answer was on
  its way. When a swap takes the element that has the focus, htmx gives the focus back to the
  element of the same id, which is not an opening: `page.js` keeps the ids of the dropdowns open,
  and drops one once the focus is out of it, after a `focusout` or a swap.
- **A tree with a search.** With `has_search`, the tree's lists of nodes come under a search
  field. The server filters the nodes (`TreeView.found`) and sends only those shown. A search, a
  click on a node, or an app's change of the nodes swaps only the lists (`-list`), never the
  search field, which keeps the focus and the text being typed. Each node's button keeps the id
  of its position in the whole tree, not among the nodes shown, so htmx gives the focus back to
  the button that had it. The arrow of a node that the search expands is disabled, and a post of
  it, from a stale page, swaps the lists back. `page.js` shows the field's clear button, as for
  a table's search (`data-search`, `data-clear-search`). With `max_height`, the lists keep their
  scroll through a swap, as a table's frame does (see below), but the nodes of a new search
  come from the top: the lists' key is their search.
- **A part that scrolls under `max_height`.** A swap puts an element scrolled to its top in the
  place of the old one: a table of records whose frame the user scrolled would jump to its first
  row at a click on a row. So `page.js` reads the scroll of each `data-keep-scroll` element at
  `htmx:oobBeforeSwap`, and sets it on the new element of the same id at `htmx:oobAfterSwap`,
  if the attribute's value, a key, is the same. The page compares the keys, not the renderer:
  a renderer can render a part twice for one answer, once alone and once in its container, and
  one session serves several tabs. Each fragment's swap empties what the last one read: a
  deletion adds no element and fires no `oobAfterSwap`.
- **A drop-down list swapped while open.** When the app updates a multi-combobox, the response
  replaces the entire control.
  Each box has an id made from its key, so htmx gives it the focus back. But the dropdown is
  open only while the focus is in it, and a closed one's boxes take no focus. So `page.js` keeps
  it open through the swap with `dropdown-open`, on the element swapped out too: htmx gives the
  new element the old one's classes until it settles, and gives the focus back before.
- **Ranges.** A range slider stacks two range inputs on one track, only their handles taking
  the pointer. The lower input draws the track and the fill between the handles, from the
  handles' positions (`--range-low`, `--range-high`), as daisyUI's fill only reaches one
  handle. The inputs count steps, so a decimal step needs no decimal arithmetic in the page.
  Each posts both positions, as the page shows them, and the server takes them by
  `RangeSliderMixin.moved`. While dragged, `page.js` stops a handle on the other. When the two
  meet in the upper half of the track, the low one goes on top (`data-low-on-top`): the high one
  can't move below it, so a press there moves the low one down. A date range is two date
  fields, each posting its end. The end that followed the one set swaps alone, never the field
  typed in.

## The page's scripts

- **One script per domain.** The scripts are files of `webcore/static/`, in the hashed
  addresses of `page.py`:
  - `page.js` runs in the `<head>`. It applies the theme before the body paints, and holds the
    common controls, the request and session headers, the post numbers, the protection against
    stale fragments, the loading of the libraries, and the `MutationObserver` that runs each
    script's work after a change of the page.
  - `tables.js` runs once after `page.js`, before the body: row activation, cell editing, the
    check-all box, a large table's scroll windows, and its clipboard.
  - `charts.js` loads with uPlot, `maps.js` with deck.gl, and `meshes.js` with vtk.js, once
    the page shows the first chart, map or mesh.
- **Compressed once, kept by the browser.** `CompressedStaticFiles` (`staticfiles.py`) reads and
  compresses each file at gzip level 9 at its first request, in a thread, and keeps both forms in
  memory: about 6 MB for all of them. `GZipMiddleware` would compress a file again at each
  download, on the event loop that every session shares: 150 ms for vtk.js. Requests that come
  while a first one compresses compress too, without a lock: the first file kept is the one that
  every later request gets. An address whose `?v=` names the content served gets
  `Cache-Control: public, max-age=31536000, immutable`, so the browser doesn't ask again. Any
  other address, such as an older page's, gets `no-cache`, so a browser never keeps new content
  under it. A weak `ETag` lets the browser keep its copy (304). A request of a range of bytes, or
  of a file outside the folder's own, goes to Starlette's `StaticFiles`, uncompressed.
- **Classic scripts, no bundler.** Each script keeps its code in a closure, and shares only
  what the others use, under `window.ComposeUI`: `dispatch` from `page.js`, and the `sync`
  functions of `charts.js`, `maps.js` and `meshes.js`, which they add once loaded. `page.js`
  calls them from its observer.
- **The library, then the script.** `page.js` loads uPlot, then `charts.js` (deck.gl, then
  `maps.js`; vtk.js, then `meshes.js`), one after the other. A failed load is forgotten, and asked
  again on a later change of the page, up to five times: never as the other file arrives. Once both
  are there, each change of the page goes to the script before any check that a chart is shown, so a
  chart swapped out is moved or destroyed, and a map finalized.
- **A chart updated in place.** The figure gives the version of its JSON without the points and the
  hidden series (`data-chart-version`). When a swap brings an element of the same version,
  `charts.js` moves the uPlot chart into it, hides and shows its series, and gives it the new points
  with `setData`. The chart keeps the user's zoom and cursor, and the page skips the cost of a new
  uPlot chart. The chart follows its element's size, so it takes a new `height`. Another version
  destroys the chart and draws a new one, at the region shown. The points of stacked bars and
  histograms are in the version: `charts.js` builds their bases and bins from the points once, when
  it draws them. Each series' `whole` flag is in the version too: a series whose values stop being
  whole numbers is drawn again.
- **A chart's hidden series.** uPlot hides or shows series at a click in its legend, several with
  Ctrl held. `charts.js` then posts what changed, by the series' keys, as the state wanted rather
  than a toggle. The answer always holds the figure, with the hidden series of the view: a figure
  rendered before the click, such as a job's, can arrive between the two and show the series again
  until the answer. A key that the chart no longer has, from a page not up to date, changes nothing.
  The server refuses a disabled chart's post, so the page stops the click before uPlot gets it
  (`data-chart-disabled`, outside the version): it never shows what the view does not hold.
- **A chart's region.** The page keeps the part that a chart shows (`ChartPlace.region`), ahead of
  the server: a range per axis, null while it fits the data. Each scale's range function returns
  it first (`rangeShown`), so the zoom never goes through uPlot's own, which rounds a log axis
  and can't tell a zoom from a fit. At the end of a drag, or at a double click, `charts.js` posts
  the region, one post at a time and the last one after the answer (`postRegion`). The figure
  gives the app's region in `data-chart-region`, apart from the version, with a number that counts
  the regions that the app set. A swap with the same number keeps the page's region, which the
  user may have changed since. Another number takes the app's. A post carries the number that
  the page showed: the server drops the region of an older one, because the app's came after.
- **A chart's toolbar.** The element of the plot holds what a drag does (`data-chart-drag`), also
  when the toolbar is hidden. A disabled plot takes no gesture (`data-chart-disabled`). A click on
  Zoom or Pan changes it in the page at once, and posts `drag_mode`. The server answers with the
  figure, though the page shows the mode already: an answer on its way, drawn before the click,
  would else leave the page in the other mode. uPlot has no pan. Its own drag starts in the mode
  `zoom` alone (`startZoom`), and `moveWithDrag` moves each axis by the part of the plot that the
  mouse crossed, a log axis in its logs, once per frame. It posts the region at the end of the drag.
  A swap that draws the chart again in the middle of a drag goes back to the last region that the
  server knows (`ChartPlace.settled`).
- **A chart's log ticks.** uPlot starts the ticks of a log axis at the start of its range, which
  gives ticks that are not round, or no end to them. `logTicks` gives them instead: the digits of
  each power of 10, or even steps when the range holds few of these.
- **A chart's axis numbers.** uPlot's own texts round to 3 decimals: 0 for 1e-8, and the same text
  at several ticks of a narrow range. `numberTexts` writes them instead, for a chart and a heatmap,
  with up to 15 significant digits, in the browser's language. A number nearer to 0 than 0.001, or
  from 1e12, gets a power of 10, such as `1e-8`: each one on a log axis, all or none on a linear
  axis, so that its numbers compare at a glance. Where long numbers would touch along the bottom, a
  linear axis labels one tick in 2 or more, and leaves out a label that the canvas' edge would cut
  (`textsWithRoom`). `numberAxisSize` gives a chart's vertical axis the room of its longest number,
  up to a quarter of the chart. Past it, on a phone, the numbers get powers of 10 when these are
  shorter. The axis narrows only with the chart: the plot would else shift under a drag each time a
  long number comes and goes.
- **A chart's colors.** The series take the stylesheet's `--cui-series-0` to `--cui-series-7`,
  a copy of `chartcolors.SERIES_COLORS` that a test checks: as CSS variables, they follow the
  light or the dark theme, as the browser or the header's Theme menu picks it, without the
  server. `charts.js` resolves them each time it draws a chart, and so does a theme's change. The
  theme's roles, such as `primary`, are for the page: in a monochrome theme, several series
  would be the same ink.
- **A chart's bars.** The server places the bars: the JSON of a chart holds each bar series'
  offset and width (`ChartView.bar_slots`), and the room between two bars' x. A series of
  another kind takes no room, so a line stands at the categories, over the bars. Without
  categories, `charts.js` adds half of that room to each end of the x range, so that the first
  and the last bar show whole. A zoom shows as it is.
- **A chart's stacked bars.** The server sends each stacked bar series its bars' bases
  (`ChartView.stack_bases`), by the points it sends, and each y axis how far its stacks reach,
  which its range takes in: uPlot fits a series' own values, which the legend keeps. The bars'
  builder draws each from its base (its `y0` and `y1` facets), and the hover shows no dot on a
  stacked bar, which would stand at the series' own value. Textual's plotext has no base:
  each bar goes from 0 to where it ends, the stack's last series first, which the others then
  cover.
- **A chart's histograms.** uPlot's bars' builder takes one width for all the bars of a series,
  at most the room between two x: it can't draw bins of different widths. The server sends each
  histogram where its bins end (`ChartView.bin_ends`), by the points it sends, and never thins
  them: a bin left out would be a hole. `binPaths` in `charts.js` draws a rectangle across each
  bin, and the x range takes the last bin's end in. uPlot fits a y range to the points in the x
  range only: on a zoom, a bin that starts left of the view would lose its top. `reachBins` keeps
  the x range that uPlot sets first, and widens each y range to the bins that reach into it.
  A bin holds the cursor from its start to its end (`binAt`, as `ChartView.bin_at`): the legend
  shows that bin, not the point nearest the cursor, which can be the next bin's start. A
  histogram that overlays another (`ChartView.overlaid`) gets its opacity, which the script mixes
  into its fill.
- **A chart's horizontal bars.** `charts.js` turns the x scale upright (uPlot's `ori: 1`,
  with `dir: -1` for the first category at the top) and the y scale along the bottom, and puts
  their axes at the left and the bottom. uPlot's bars' builder then draws the bars along the y,
  from the same facets. uPlot gives a left axis a fixed width: `fittedAxisSize` measures its
  widest value, so that a category's name shows whole. A click posts the pointer's height as
  the x and its left offset as the y. The rest of `charts.js` names the scales as before: the
  x range, the region, and the image's address stay those of the x.
- **A chart's bounds.** `charts.js` wraps each scale's range function last, so that an axis'
  bounds (`Axis.minimum`, `Axis.maximum`) win over the bars' 0 and the reference lines. Only the
  region wins over them. New bounds clear it in the core (`_fit_new_bounds`).
- **A chart's times.** A time axis' values are seconds since 1970, in UTC, on every backend.
  The page shows them in UTC whatever the browser's time zone: uPlot's `tzDate` and the legend
  read them as `Etc/UTC`. So a naive `datetime`, which the core takes as UTC, shows as the app
  wrote it, as Qt (`DateAxisItem(utcOffset=0)`), Textual and matplotlib show it. The server
  sends how precise the times are (`time`: `day`, `minute` or `second`), which the legend shows.
- **A pie chart.** uPlot draws x against y and has no pie, so the server draws a pie chart as
  an SVG, from the slices' places that the core computes, and the page loads no script for it.
  A slice's arcs go in two halves: one arc from a point to itself draws nothing, so a slice of
  a whole turn needs two. Its colors are the theme's CSS variables, in the order of the
  series of `charts.js`. Its Save Image is a `GET` form that names the format: `charts.js`,
  which makes a chart's link follow its select, loads only for a uPlot chart.
- **A heatmap.** uPlot draws no cells. `charts.js` gives it the ends of the columns and of
  the rows as data, which the scales fit exactly, and paints the cells in a draw hook, in the
  colors that the server sends (`HeatmapView.cell_colors`). With `show_values`, the server also
  sends each value's color (`inks`), and the script writes a value only where it fits its
  cell: only the page knows the cell's size in pixels. The server sends every value's text,
  also when the cells write none: the legend shows the hovered cell's, which `cellAt` finds as
  `HeatmapGrid.cell_at` does. A swap keeps the region: the core clears it as the cells' edges
  change (`_fit_new_cells`). A click
  posts its point in the axes' values, and the server finds the cell.
- **A map's points.** The server computes each point's color (`map_marks`), as it does a
  heatmap's cells, and sends `null` in place of the colors, the radii or the texts when all the
  points share the default: a map without data sends only the coordinates. deck.gl writes the
  hovered point's text as its tooltip's `text`, never as HTML. The legend is HTML under the
  canvas, as a `ColorLegendView` is.
- **A text editor's Copy all and Save.** `page.js` copies the `<textarea>`'s value, and saves
  it as a file made in the page (a `Blob` URL with the `download` name of `export_filename`),
  not by a route of the server. The field posts an edit after a pause, or as it loses the
  focus: a click on Save fires that post, which a download from the server could overtake.
  The `Blob` URL is a top-level download, not a fetch, so the page's policy allows it.
- **A text editor's colors.** The `<textarea>`'s own text is transparent, over a `<pre>` that shows
  the text: a `<textarea>` can't color its text or highlight a search's matches, which the Custom
  Highlight API draws in the `<pre>`. Both have the same font, line height and padding, and
  `page.js` gives the `<pre>` the field's scrolling. Typing writes the new text in the `<pre>` at
  once, plain. The answer to an edit's post brings the `<pre>` alone, colored for the text posted
  (`WebTextEditorRenderer.dispatch`), never the field. `page.js` keeps it only while its text is the
  field's: the answer to an older edit is replaced by the plain text, until the next answer. The
  numbers of the lines are a third `<pre>`, at the left. Each line of the text under the field, and
  each number, is a block: in a narrow frame, where the field and that text wrap at the same places,
  `page.js` gives each number its line's height, again when the field's size changes (a
  `ResizeObserver`) and after each swap. The renderer keeps the colored lines of the last text it
  rendered: a page load colors them again only for another text, language, or read-only state, as a
  read-only text of 1 MB takes about 2 s.
- **A text editor's Tab.** `page.js` inserts the spaces with `document.execCommand`, so that
  the browser's undo takes them back and the field posts them as it posts typing. Escape, then
  Tab, lets the browser move the focus, so that the keyboard can leave the field.
- **The system's notifications.** The notification bar carries what `page.js` needs as data
  attributes: the number, title and text of the last message for the system (number 0 if none),
  the permission the server knows, and a count of the app's asks. The bar keeps that message
  after it clears its own: an information goes after 5 s, and a tab behind can poll once a
  minute. `page.js` keeps the last number and count that it saw, from the page's load: a new
  number shows the browser's notification if the tab isn't in front, and a new count asks the
  permission. Between two answers, only the last message counts. A reload shows and asks nothing
  again, and so does a woken session's page, which reloads (`page_tag`). The ask runs as the
  answer to the click's post arrives: a browser can ask only within a short time of a click, so
  a slow callback may ask nothing, and the permission stays `ASK`. The page posts the permission
  to the bar's widget route at its load and after an ask, only when it differs from the
  server's. It doesn't watch the permission's `change` event: headless Chromium fires none, so
  no test could check it, and the next load reports the change.
- **The order of the listeners.** Listeners of one event and phase run in the order they were
  added, and `tables.js` adds its after all of `page.js`'s. `page.js`'s captured Enter
  dispatches `activate`, which selects a row, before `tables.js` activates it. A cell's Escape is
  captured: else the sidebar's Escape in `page.js` would first move the focus, and the cell
  would post the text typed.
- **A row opened from an older page.** A click selects its row before `tables.js` posts the
  row's opening, and a selection's callback can give the table new rows meanwhile. The row's
  index, or its position in a large table, then names another row. Each table's `<tbody>`
  carries the version of its rows (`data-version`), which the renderer counts up with each new
  `rows` or order, and the opening posts it. The server opens the row selected when the version
  posted is older: the selection follows its row. A double click posts the version that its
  first click saw. When that click's answer gives new rows before the second click, the second
  click lands on another row: `tables.js` stops it on `window`, before `page.js`'s listener on
  the document posts its selection.
- **Types without Node.** The scripts carry JSDoc types. `make js-check` checks them with
  TypeScript's compiler, a binary, in strict mode, with `noUncheckedIndexedAccess`: an element read
  from an array or a map may be missing (`js/tsconfig.json`). `js/composeui.d.ts` declares the
  globals, the JSON of a chart and of a map, and the events of htmx; `make web-deps` downloads the
  declarations of htmx and uPlot beside it. The bundles of deck.gl and vtk.js have none: their
  classes are unchecked. A JSDoc cast, such as of `event.target`, is not checked: it says what the
  page holds.

## The mesh view

A `MeshView` is the largest thing that the page draws: its surface can be megabytes. The
renderer (`WebMeshRenderer`) and `meshes.js` keep it out of the fragments.

- **The core makes the surface.** `mesh_surfaces` in `core/_views/meshes.py` turns sets of
  cells into triangles, the faces' edges without the diagonals of split quads, and the line
  cells. It keeps the faces that one cell of the set has, as VTK's `vtkDataSetSurfaceFilter`
  does on Qt, and sorts two keys per face to find the shared ones (`np.unique` on rows took
  three times as long). The renderer makes a part per shown group, then one for the other cells.
- **One face at each place of a 2D cell.** A MED mesh holds its 3D cells and the 2D cells of their
  skin. Two faces of the same points flicker: the graphics card draws one or the other at each
  pixel. `own_places` keeps the 2D cell, so that a group of faces keeps its color, and Qt calls it
  on the surfaces that VTK finds (`_draw_own_places` in `qmesh.py`), which are faster to make.
  The surface keeps two cells per face, the 2D cell and the 3D cell under it. A field's value is
  the 3D cell's, or the 2D cell's where it is NaN (`first_values`). So the geometry doesn't
  depend on the field, and a change of field sends no surface. The other cells' part is apart:
  the groups' faces come forward of it (see "Depth offsets"). `_GEOMETRY_FORMAT` is in the
  geometry's version: raise it when the same mesh gives other surfaces, as a browser keeps the
  old ones.
- **The fragment holds the look, the route the geometry.** The element's `data-mesh` JSON holds
  the parts' colors in both themes, their opacity and edges, the view's own camera or the fit,
  and the geometry's version: a hash of the mesh's `digest`, `shown_groups` and
  `other_cells`. A change of edges, camera, title or height sends this JSON alone.
  `GET /_composeui/widget/{id}/mesh?version=...` gives the geometry, as `picture` gives an
  image: the session's lock guards the lookup and the read of the view, and the surface is
  made outside it, in the thread pool. A wrong version, another kind of widget, or no session
  answers 404. Its address names its content, so the browser keeps it (`private`, `immutable`).
- **Binary, not JSON.** The body is a JSON header's length and the header, then the points as
  little-endian float32, then each part's triangles, the cell of each triangle, the edges and
  the segments as uint32, each on 4 bytes, so that the script reads typed arrays in place.
  The gzip of the responses applies. The renderer keeps the last geometry, by its version: a
  page load, or a second tab, doesn't make it again. It makes one geometry at a time, so a
  request that arrives while the geometry is made waits for it, such as the field's request
  that the page sends at the same time.
- **One render window per widget, across swaps.** A swap of the fragment brings a new
  element: `meshes.js` moves the old element's canvas into it, applies the new JSON, and
  fetches the geometry only when its version changed. An answer for a version that the page
  no longer shows is dropped, also once the mesh is gone (`mesh=None`). A failed fetch ends
  the element's `aria-busy`; later changes of the page ask again, until five fetches failed.
  When the widget leaves the page, the script deletes its render window and frees its WebGL
  context at once: a browser keeps about 16.
- **A field apart from the geometry.** The core makes a field's positions on its scale, from 0
  to 1 (`field_coloring`): the magnitude or the component, the range, and NaN for no value. The
  JSON holds the scale's `table(256)` and the field's version: a hash of the geometry's version,
  the digest of the field shown (`MeshField.digest`), the field's name, the component shown,
  and the range. A field's digest is made the first time it shows, so a mesh's other fields
  are never read. The mesh's `digest` leaves the fields out, so a change of field sends no
  surface.
- **The field's route.** `GET /_composeui/widget/{id}/mesh-field?version=...` gives the
  positions as float32, one per point of the geometry, or one per triangle, then per segment,
  of each part, in the geometry's order. A field on the cells' corners gives 3 per triangle,
  then 2 per segment: each one's cell's value at its point, which `corner_numbers` finds. The
  geometry keeps where each part's triangles and segments are in its body, and reads them
  back, rather than keep them twice. The session's lock and the cache headers are those of
  the geometry's route. The renderer keeps the coloring, and picks the positions from it again
  at each request. A change of the scale's colors keeps the positions and their version.
- **The field on the page.** `meshes.js` fetches the positions when the field's version
  changes. It draws them once both the field and the geometry are at the JSON's versions,
  whichever arrives first. The parts of the groups, or the whole mesh, map them through a
  lookup table, interpolated before the mapping, as on Qt. The part of the other cells keeps
  its grey. For a field on the cells' corners, the script gives each colored part's faces and
  lines points of their own, a copy of the geometry's at each corner, moved with them by a
  deformation: two faces that share a point show their own values there. Qt does the same
  with the surface that VTK finds (`_own_corners` in `qmesh.py`). The edges keep the shared
  points. The script sets the positions on the actors again only when the geometry, the
  field, the scale's table or the theme changes: vtk.js sends them to the GPU again, and a
  swap such as a camera's answer changes none of them. The legend is HTML under the canvas,
  made by the same function as a `ColorLegendView`'s.
- **A deformation apart from the geometry and the field.** The core gives how far the field named
  by `deformation` moves each point (`mesh_displacement`), and the renderer keeps it at its mesh
  and field (`MeshDisplacements`). The JSON holds the scale and the deformation's version: a
  hash of the geometry's version and the digest of the field. The scale is not in the version.
  `GET /_composeui/widget/{id}/mesh-deformation?version=...` gives float32 x, y and z per point
  of the geometry, in its order, with the session's lock and the cache headers of the geometry's
  route. `meshes.js` keeps the geometry's points apart, and gives the parts the points moved by
  the displacement times the scale, once the geometry and the deformation are at the JSON's
  versions. It moves them again only when one of the two versions or the scale changes, so a
  swap such as a camera's answer moves nothing. The fit is of the points moved, which the server
  computes at each change of the scale: about 20 ms for a million points, and 45 ms for groups
  shown alone. The page shows it at once, also while the displacements of a new deformation are
  on their way, or when they can't be fetched.
- **The user's camera.** `meshes.js` posts the camera once a move ends, after a pause
  (`camera` event). The server sets it inside `stop_refresh()` and emits `camera_changed`, so
  the page gets no fragment back. A camera in the JSON that differs from the one the script
  last set or moved is the app's: the script shows it and posts nothing. Until a move's post
  is answered, the server's camera is older than the user's: a swap in that time, such as of
  a new description, keeps the user's camera, which the post then sets. A disabled view drops
  the post, so its swaps show the server's camera. vtk.js's own keys
  (wireframe, reset) are off: they would change the view without the server knowing.
- **The fit, at the canvas's width.** For a camera of `None` or a `CameraPreset`, the JSON holds
  a fit (`MeshFit`) in place of a camera: the side, the focal point, and for each corner of the
  box of the cells drawn, how far it stands toward the camera and the distances past it that fit
  it in the width and the height. Only the distance depends on the canvas's width, which the
  server doesn't know, and which differs between two tabs of a session. `meshes.js` takes the
  largest of `toward + max(width / aspect, height)`, as `MeshFit.camera` does on Qt: the Python
  code does the geometry, the script one line. It fits again at each size that the
  `ResizeObserver` reports, until the user moves the camera: a drag stops it from its start, as a
  key does. The renderer keeps the last fit, by the mesh, the groups, `other_cells`, the
  preset, the displacement and its scale: the box of a large mesh's groups takes a while, and
  each change of the view draws the fragment again.
- **One lamp, as on Qt.** The JSON holds the faces' ambient share and the lamp's place
  (`MESH_AMBIENT`, `MESH_LIGHT_POSITION`). `meshes.js` removes the light on the camera that
  vtk.js made at its first draw, which lights the three sides of a box seen from the iso side
  alike, and adds one camera light. A light left beside it would add to the lamp: the tests
  compare each side's shade with the lamp's angle, on Qt and in the browser.
- **The orientation axes, in SVG.** vtk.js has no widget like VTK's
  `vtkCameraOrientationWidget`, which Qt shows: its `vtkInteractiveOrientationWidget` is a grey
  cube whose faces it picks in the pointer's moves, in its own time. `meshes.js` draws the axes
  in an SVG over the canvas instead, from the camera at each of its changes. A click on a dot is
  a move of the user's, posted as a turn is. A press on the axes captures the pointer: past 3
  pixels, its moves turn the camera, 2 degrees a pixel (`azimuth`, `elevation`), and its
  release posts the turn instead of the click. When a swap hides the axes during a drag, the
  drag ends and posts its turn: the browser sends no event for a removed element, and the next
  swap would set the server's camera back. The dots are elements of the page, so a test clicks
  them as a user does. The image draws the canvas alone, so the axes stay out of it.
- **The image, made by the page.** Save Image needs no route: the server has no WebGL to draw
  the mesh. `meshes.js` paints the parts in the light theme's colors, with edges twice as
  thick, and vtk.js captures the canvas (`captureImages`, `scale`). The canvas has a pixel per
  device pixel, so the scale is 2 divided by `devicePixelRatio`: the image has two pixels per
  page's pixel on any screen, as on Qt, and its texts and edges keep their size in it. The
  script then paints the page's colors again, and draws the capture under the title and over
  the legend on a canvas of its own. The JSON holds what the legend needs: its title, the
  scale's colors and the ticks. The page makes the file's name from the title, as Qt does
  (`image_name`). The markup holds no file name: it would be a changed copy of the title, and
  a view's text must show exactly as set (`test_every_view_text_is_escaped`). vtk.js captures
  at its next draw, which it asks for on a later task. A repaint before then, such as a swap, a
  field loaded or a change of theme, would put the page's colors in the image. So the script
  draws at once, and the capture happens in the click's task. The page's colors come back in
  the promise's callback, before any other event.
- **Depth offsets.** vtk.js resolves lines on faces with polygon offsets, as VTK does. A
  group's faces come forward, so that they win over the other cells' faces they lie on, and
  their edges come forward as much, so that the edges stay in front.
- **The clipping range before each frame.** vtk.js doesn't reset the camera's clipping range when
  it renders. The script makes the render window and sets the camera before the geometry comes,
  so the range is that of an empty scene. A frame with this range has no usable depth: back faces
  draw over front faces, and hidden edges show through opaque faces. `showGeometry` resets the
  range after it adds the actors and before `paint` renders. `setCamera` and the keyboard
  handler also reset it before a frame; vtk.js's interactor style resets it during a mouse move.
- **The style block of vtk.js.** npm's file starts with a block that adds a `<style>` element,
  the CSS of vtk.js's own widgets, which the page doesn't use. The page's policy refuses it
  (`style-src 'self'`), and the browser would log an error at each load, which the browser
  tests fail on. `make web-deps` removes the block and checks the result's SHA-256, so a
  change of that block upstream fails there. vtk.js needs no `unsafe-eval`; it holds code
  that starts workers from `data:` addresses, in modules the page never calls.

## Tables on the web

- **A large table's frame.** `WebSourceTableRenderer` draws a window of rows between two filler
  rows (`style` heights, which the policy allows) that give the scroll bar every row's height.
  `tables.js` posts the first row shown once the scroll stops outside the window. Only the
  `<tbody>` comes back (in a `<template>`, as a table's parts), so the scroll position stays.
  Browsers cap an element's height: past `SOURCE_TABLE_SCROLLED_ROWS`, a filler's row height
  stands for more than one row. The page maps the scroll position through the fillers as drawn,
  and posts the row under the headers with its offset. The server sizes the filler above the
  new window so that this row stays there, the frame's height kept. A new order swaps the whole
  frame, back at the top. Any other new frame, such as when its page shows again, goes back to
  where the user scrolled: `tables.js` keeps the scroll position of each frame, in
  `sessionStorage` while the page loads again. The session keeps one window for all its tabs.
  So when the rows that come do not cover the frame, the page posts where it is scrolled to.
  The frame turns scroll anchoring off (`overflow-anchor`): the browser, which follows the row
  that has the focus as it is swapped, would scroll to the end.
- **A table's parts.** A sort, a search, or a filter swaps only what it changes (the headers'
  row, the `<tbody>`, the count, the filter bar), never the search field being typed in. The
  bar goes last in the response: it may hold the element that sent the request (the filter
  editor's form), and htmx swaps no fragment after that one is gone. The `<tr>` and `<tbody>`
  go each in a `<template>` of its own: bare, they switch htmx's parsing of the whole answer to
  a table's rules, which mangles the fragments after them. An invalid filter value swaps only
  its message, which `syncInvalidFields` marks the field by.
- **A row's detail is a row of the body.** An expanded row of a `RecordTableView` is followed
  by a `<tr>` whose one cell spans the columns and holds the detail's fragment. A toggle swaps
  the `<tbody>`, details included: the detail's renderer is kept while its row is collapsed, as
  its view is, and forgotten once the table drops the view. `shows` is true only for the
  details of rows shown, so a hidden one is not drawn. The arrow's button has an id of its
  row, so that htmx gives it the focus back after the swap.
- **A row's menu is a popover from its row's last cell.** Each row ends with a "⋮" button.
  Only the menu's row holds the list of entries, so a long table sends no list per row. The
  list is a popover, anchored to its button by CSS anchor positioning: the table's frame,
  which scrolls, would cut a list inside it. The button's click posts the row, and the answer
  swaps two cells only: the menu's row's, with its entries as `row_menu_opened` left them, and
  the one that held the list before, without it. The server keeps no open or closed state:
  each swap of the body holds the list of the row opened last. `tables.js` keeps that state.
  It shows a list that arrives while its button has the focus, if the list was open or the
  button was clicked, and not when the focus is on the button by chance. It hides the list
  as the focus leaves the menu. An entry posts its place in the
  menu and the number of the opening, not its row: the table acts on `menu_row`, which
  follows its row through new rows. It refuses an older opening, a row gone, or an entry
  disabled or hidden since. The entries' own renderers refuse every event (`passes_events`):
  only the table's checks apply.
- **A check-all box posts its state.** A click does what the page showed, partly checked to
  checked, not what the server would decide from its own rows, which a stale page may not show.
- **A cell's widget posts a digest of its row.** A button, a link, a check box, a
  drop-down list or a file path names its row by its index, and a digest of the row's cells
  (`_row_digest`). At the same index, a stale page may show another row: the server refuses the
  post, and swaps the table back. The digest is of the row itself, not a count of the changes of
  `rows`: a job that changes other rows, such as a progress column, refuses no click on this one.
  A check or a choice that the server applies swaps its row's `<tr>` back by its id, though the
  page shows it already: the row's widgets then post its new digest, and its links show their
  new addresses. Only that row: a whole body would grow with the rows, at each click. When the
  rows shown change too, such as a row that a sort on its column moves, the `<tbody>` comes back
  instead. A row span that depends on the edited cell, through an override of
  `shown_cell_styles`, changes the rows under it too, which keep their old cells until the next
  swap of the `<tbody>`.

## Widget ids

Each element of the page that the server swaps or posts to has an id, `cui-<number>-<role>`
(`WebRenderer.render`). A session resolves an id only among its own renderers
(`RenderTarget.renderers`). A session never gives one id to two views: a page left open in
another tab of the same session, or a post that arrives late (a hole in `PostOrder`), names a
view that is gone, and gets 404. It never acts on the view that came after it. Ids made from
`id()` broke this: Python gives a freed view's address to a new object, so the next record of a
list took the id of a record deleted.

- **Views in fields.** A view in a field of the main view, at any depth, takes its field's number
  (`FieldIds`): its place in a breadth-first walk of the app's main view, in decimal, from 1. The
  app numbers its template once; a path that no session had yet, such as a field that a session's
  own code filled, takes the next number, under a lock. So a field's view has the same id in each
  session of a process, and after a wake.
- **Other views.** The records' views of a list, a table's details, a language menu's actions
  and the views under them take the next number of the session's counter, after a `0`:
  `cui-07-button`. The counter never gives a number twice. A field's number never starts with
  `0`, so the two never meet, even where the case of a letter doesn't count, such as an
  upload's folder on Windows. A view outside any session, such as a test's, takes a number of
  the process's counter. The parts of a form row in a list, such as its label and its field,
  share their number, apart by role, as in a field.
- **When the walk runs.** `RenderTarget.numbering_fields` walks the views in fields at each render
  pass: the whole main view at the session's first render (about 2.5 ms for 1,275 views), and a
  page's or a tab's own view at its first build (`_BuiltWhenShown.build`). It holds a map of
  `id(view)` to the view, its number and its path, on the session's lock, and drops it at the
  pass's end. The map holds its views, so no other object takes the `id()` of one while the pass
  runs. A pass inside another, such as a tab built by its page's build, keeps the outer map.
- **A page's path.** A page or a tab not built yet keeps the path of its view's field, which the
  pass that rendered it gave (`RenderTarget.field_path`). Its build walks from that path only, so
  a view that the app put in a field under it since still takes its field's number. A page's
  first build then costs the same whatever the number of other pages: about 1.7 ms with 80
  pages of 5,055 views. A page or a tab in no field, such as one in a list's record, keeps no
  path: its views take counter numbers.
- **A field's number held already.** A dialog inside a page not built yet renders with the
  session. An app that replaces such a dialog before its page is built: the new dialog finds
  its number held by the old one, and takes a counter number instead.
- **The number stays on the view.** The view keeps the number of its ids in an attribute of its own
  (`WEB_KEY`), set past attrs, so a view's class needs a `__dict__`, as `define_view` makes it.
  The renderers that a [page freed](#pages-freed-and-built-again) makes again then take back the
  same ids. The parts of a form row in a list share one number from then on. Only the views that
  the page freed take back their number (`RenderTarget.claiming`): a copy of a view has its number
  too, and gets another one. The session keeps a bit per number freed, so that no view that the
  app makes meanwhile takes it, and so that a post that names it is told from one that names
  nothing.
- **A list's items.** A list's item wrapper, `<list id>-item-<number>`, takes a counter number as
  it is first sent. The list keeps each view it sent with its number until the next send, so a
  `delete` fragment names the wrapper of a view gone.
- **A record's view gone and back.** A list or a table forgets the renderers of a view it drops
  (`_forget`): they leave the session's map, and a dialog of the record leaves the page's end
  (`left_page`). A renderer that the map doesn't hold, or that is inside one, sends no fragment,
  which the page has no element for, and takes no event: also a view that the record's code
  made since, such as a nested list's new item, a dialog or a large table. Its changes that wait
  for the next answer stay: they go out if it comes back first. An app may keep the view, as a
  cache does, and give it back: `_remember` registers its renderers again under the same ids. A
  dialog of the record goes back to the page's end (`came_back`). No other view took the ids: a
  counter's number is never given twice, and the session holds the id of a dropped view of a
  field (`RenderTarget.drop`), which a view later put in that field doesn't take.
- **A view in one session only.** A view belongs to one main view. A renderer that adopts a view of
  another session raises `ValueError` (`WebRenderer.check_session`), and so does the session for
  a view in a field of its main view. Such a view would show the other user's changes, and
  refuse each post. When the view is on a page or a tab, the build that raises takes down what
  it made (`_BuiltWhenShown._unbuild`): the page stays not built, and the session goes on.
- **Links that read a view's file.** A table's CSV, a console's text and a chart's image are
  plain links, or a form's GET for a pie's image: no header names the page's session. Their
  address names it (`RenderTarget.resource_url`, `session=<page_tag>`), and their routes refuse a
  request without it or with another one with 404, never a redirect, which would save the page
  as the file. After a wake, the counter starts again: an old page's link could name another
  view. An image's and a mesh's addresses name their content's digest (`version`) instead: a
  session serves them only at that digest, so they need no tag, and the browser keeps them over a
  wake.
- **Uploads.** A field's upload is kept in `uploads/<widget id>/`, which a wake keeps: a field's
  id then names the same folder again. A table's cell uploads, in `uploads/<table id>/`, are
  removed when no cell holds them, but only those that this session made: after a `--reload`
  whose code moved the fields, another table can have the id of the folder.

## Order and sessions

The server handles the posts of a page in order, in the session that its cookie or its
address names.

- **Order.** The server handles a page's posts in the order that the page sends them
  (`order.py`). Without it, a field's value, posted as a click on a button blurs the field, can
  reach the server after the click. `page.js` sets a page id and a number on each post in
  `htmx:beforeSend`. The routes await its turn on the event loop, no thread held, for at most
  `ORDER_TIMEOUT` (2 s) for a post that never comes. Scroll windows (`hx-sync="this:replace"`)
  carry none: one that is replaced may never be sent. A session keeps the order of `MAX_PAGES`
  (32) pages. Save's form (`cui-save`), submitted without htmx, carries no header: `page.js`
  sets its hidden `page` and `post` fields as it is submitted. Holding the posts back in
  `page.js` fails instead: htmx drops a held request whose element a swap has since replaced,
  and gives no promise to wait on for a trigger's request.
- **Sessions.** A signed cookie maps to a `WebSession`, which holds its renderers by id and an
  `RLock` (the timers of the status bar and of the notification take it through
  `call_on_main_thread`). A request whose session is gone answers `HX-Refresh`. The tabs of a
  browser share one cookie. So a tab left open on a page of an ended session sends the cookie of a
  newer tab's session. The session ended when the server restarted, or when it expired. The newer
  session doesn't have the views of the page. Worse, it gives the views in fields the ids that the
  page shows (see [Widget ids](#widget-ids)). So each page names its session's `page_tag`.
  `page.js` sends it with each htmx request (`X-ComposeUI-Session`), and Save's form in its
  `session` field. `_session` in `routes.py` answers
  a request with another tag as if its session were gone. A plain link, such as a download, sends no
  header: the links that read a view's file name the tag in their address instead (see
  [Widget ids](#widget-ids)). Save's form of a page of another tag gets a page that says
  the study wasn't saved (`notice_response`), not the app's page, which would look saved. It says
  that the changes are lost only when the cookie names no session. A session woken from the disk
  makes a new tag, so its old page's Save gets "This page is out of date", and its work is kept.
  Pressing Save takes the focus from a changed field, whose post can answer `HX-Refresh` before
  the form leaves. So while Save is pressed, or its form is sent, `page.js` ignores a reload
  that says the page is out of date (`STALE_HEADER`, in `htmx:beforeOnLoad`): Save then gets the
  server's answer. Such a reload comes back with the page's next request. A Save that
  downloads its file leaves the page in place, and no event of the browser says that its answer
  came. So the answer sets a cookie, `cui-saved-` and the page's id, that holds Save's post
  number (`SAVED_COOKIE`). `page.js` looks for it at each answer, and every 200 ms until it
  came. Then it reloads at the next reload marked out of date, such as a `--reload` server's
  after a restart, and asks for what Save's action changed. Another press or a key ends the
  wait for the reload too.

### Reloaded pages

A page whose session or addresses are gone reloads, and says what it lost.

- **A reloaded page says why.** A reload for a page that lost something names a `ReloadReason`
  in `X-ComposeUI-Reloaded` (`RELOADED_HEADER`): `ended` when no session is in memory for the
  request (`_gone_reload` in `routes.py`), `outdated` when the request's session lives on with
  another tag, and `updated` from `StalePageMiddleware`. That session can be the page's, woken
  from the disk, or a newer tab's, the page's own having ended: the old tag doesn't say which,
  so both get `outdated`. A reload that loses nothing has no reason: a `--reload` server's, whose
  session comes back. `page.js` keeps the reason in `sessionStorage`, which is the
  tab's, before the reload, and only when it doesn't put the reload off for Save. It also keeps
  whether the request was a post: a post that gets a reload was not done, and only the user's
  actions post. A poll or a fetch is a get. The reloaded page shows the notice of its template
  (`reloaded_notice`, translated by the server) once, then forgets the reason. A lost action
  gets an alert dialog (`role="alertdialog"`, `showModal`): a corner is easy to miss, and a
  screen reader doesn't read a status that a page has as it loads. It opens after the app's
  dialogs, so it goes above them, and has no `data-dialog`: closing it posts nothing. Escape
  closes it alone (`closeOnEscape`): the browser closes the dialogs that no user's gesture
  opened together, which would post an app's dialog's cancel. It does so only while the notice
  has the focus, so an app's dialog opened above it later takes its own Escape. Another close
  request, such as Android's back gesture, still closes both. Without a lost action, a toast
  in a corner says why, as nothing waits for the user. The page doesn't replay the action: it
  named a view of the old session, and the new one starts from its first page, with other
  views and another state.
- **Pages of an older version.** After an upgrade that changes the backend's addresses, a tab
  left open asks for addresses that the server no longer serves, before any session check. So
  each page names ComposeUI's version, as a digest (`PAGE_VERSION`, `data-version` on `<body>`).
  `page.js` sends it with each htmx request and with the scripts' own fetches (`VERSION_HEADER`,
  through `ComposeUI.fetch`). `StalePageMiddleware` (`stale.py`) changes a 404 or a 405 into a
  reload (`HX-Refresh`) when the request names another version, or is htmx's and names none: a
  page from before this check. A page of this version keeps its 404, so it can't reload in a
  loop. A form's post that the browser follows, such as Save's, gets the notice page instead. The
  middleware is inside `SameOriginMiddleware`: only the app's own pages reach it with a post. The
  notice page has no session: it takes the title, the icon and the language of the server's
  template main view (`NoticeLook`), and the app's stylesheets.

### Cookies and the browser

The cookies hold what must be known before the session's main view is built.

- **The browser's id** (`MainView.browser_id`). The session cookie holds it beside the session
  id, under `BROWSER_KEY`. It lasts `browser_ttl`, or `session_ttl` if longer: a session ends
  with its cookie. It lasts at most `MAX_COOKIE_AGE` (400 days), the most that a browser keeps a
  cookie, which also takes an endless `session_ttl`. One cookie rather than two: two cookies
  could part, one cleared or expired while the other stays. The id is a random value of its own,
  so that showing it gives no session. `routes.py` gives it to the main views that a request
  builds or wakes (`building_for_browser`). It makes the id as it builds one, or just before,
  with the page that asks for the time zone (`_before_session`). A request that does neither,
  such as a poll, sets no cookie. New and the check of a study build their initial view for the
  same id (`MainView._initial_view`): an app that reads it as its view is built would read the
  server's account instead.
- **The browser's time zone** (`MainView.time_zone`, `webcore/timezone.py`). No header of a
  request gives it, and the page's first load builds the session's main view, before any script
  runs. So `page.js` keeps it in a cookie (`TIME_ZONE_COOKIE`) at each load. A browser that
  comes without the cookie gets a page that only runs `page.js` (`ask_time_zone`), before any
  session is built, then loads the address again. A request whose `Accept` has no `text/html`,
  such as a script's check of the server, gets the app at once. The time zone is fixed as the
  session is built, like the user: a post after the first page would show the server's hours
  first, and each app would need to write its texts again. Without scripts, the page goes to the
  same address with `WITHOUT_TIME_ZONE_QUERY`, which gives the app without a time zone. So it
  does when it comes again after its own reload, as a cookie then never reaches the server: it
  would reload without end. When both cookies came after all, that address goes to the one
  without the query, such as for a page reloaded after the server restarted. The cookie is the
  browser's word, so `browser_time_zone` takes only the characters of an IANA name, and any name
  that `zoneinfo` refuses gives None. The `web` extra installs `tzdata`: Windows has no time
  zones of its own, nor have some container images, and each browser would get the server's
  hours without a word. `building_for_browser` gives the time zone to the main views with the
  browser's id, for a woken session and New too.
- **A cookie that comes back** (`_before_session` in `routes.py`, `webcore/cookies.py`). A browser
  can refuse the cookies, and a proxy can take them out of the requests or of the answers. The
  page's first post then finds no session, and its answer reloads the page (`HX-Refresh`), which
  gets another session, without end. One such tab filled `max_sessions` in 25 seconds, and other
  users got an error (503). So the page that asks for the time zone also sets the signed cookie,
  with a browser's id, and a browser gets a session only once that cookie came back. At
  `WITHOUT_TIME_ZONE_QUERY` without it, the server answers with a page that says that the app
  needs cookies, and builds no session. A browser whose cookie no longer counts, such as after
  the server signs with a new key, goes through the page that asks once more.
- **A session per tab** (`WebSettings.session_per_tab`, `SessionStore.per_tab`). The cookie
  keeps only the browser's id, and the tab's address names its session (`TAB_QUERY`, `?tab=`).
  The address goes with each request that a reload, Back or Forward makes, which the page's
  script can't give a header. `_session_id` in `routes.py` reads the id: from the page's
  `X-ComposeUI-Tab` header (`TAB_HEADER`, which `page.js` sends with htmx's requests and
  `ComposeUI.fetch`), from Save's form field, or from the address of a request without
  headers. The renderers write that address with `RenderTarget.url`: an image's, a link's
  (a table's CSV, a console's text, a chart's image, a download's ticket), and a hidden field
  in a form that gets its fields (a pie's image). `charts.js` keeps the field as it writes a
  chart's image address. A page's load without the id, or with an id that names no session of
  this browser, gets a new session and a 303 to its address. A load at that address without
  the cookie, by a client that asks for no HTML, comes from one that keeps no cookie: a new
  session would get another 303, without end. `_without_cookies` answers it that the app needs
  cookies, and drops the session that the 303 named (`SessionStore.drop_unclaimed`), which no
  request with its browser's cookie reached yet (`_Entry.claimed`). A copy of a used tab's
  address in a new browser still gets its own session. An address that no route can be
  (`_ROUTE_PATTERN`), such as `/favicon.ico`, gets a 404 before any session is built: the
  browser asks for its icon at each page's load. Another address of no page drops the session
  that it made, which no tab holds. The id alone opens nothing: each store entry keeps its
  browser (`_Entry.browser`, saved beside the session as `BROWSER_NAME`), and `_entry` compares
  it as it compares the user. A request that builds no session, such as a poll, makes no
  browser's id (`_owner`), so it sets no cookie. A copy of a tab's address in another tab of the
  browser would share the session: as its page loads, `page.js` asks the other tabs on a
  `BroadcastChannel`, and moves to the page's address without the id if one shows the session.
  The session served the copy's load first: the page of its address opened,
  the fragments kept for the next answer went with the page, and so could a log out that the
  app asked for. So the tab that answers reloads, unless a Save may still answer, and the copy
  starts no download (`askingTabs`) until no tab answered in `TAB_ANSWER_MS`: the files are the
  other tab's. A reload asks nobody, as the page it replaces is gone. Web Locks would need no
  answer from the other tab, but the page that a reload replaces can still hold its lock as the
  new page asks: a reload would then lose its session. A tab that doesn't answer leaves two tabs
  sharing a session, as without the option.

### The user and Log out

With a login proxy, each session belongs to a user, who can log out.

- **The user** (`MainView.user`, `WebSettings.user_header`). `UserHeaderMiddleware` refuses a
  request whose header doesn't name one UTF-8 user, after the origin check: a request of no
  user would share another's sessions. It also refuses two of the name's or the email's header
  (`UserHeaders.refusal`), the sign of a proxy that adds its header beside the browser's. A
  missing, empty or non-UTF-8 name or email is None, so that a name in another encoding doesn't
  lock its user out. Only the id (`User.id`) keys the sessions: each `SessionStore` entry and
  each save keep the id that they were built for. The whole `User` reaches the main views
  through `building_for_browser`, so a woken session takes the name and the email of the
  request that wakes it, and nothing on disk holds them. `_entry` gives no other user's request
  that entry: it doesn't wake it, wait for its
  save, or mark it used, and the request gets a new session, whose id replaces the cookie's.
  The previous user's session stays until `session_ttl`, as their cookie may come back. A save
  holds its user in a `user` file beside it, which `_find_saved` reads again; a save without
  one belongs to no user, so a server with a login opens none made without it, and the
  reverse. The cookie keeps the browser's id with a digest of its user (`BROWSER_USER_KEY`),
  not the name: it is signed, not encrypted, and a long name could take it past what a
  browser keeps. Each user of a browser gets an id of their own. New, the check of a study and
  a `--reload` save build their initial view for the same user (`MainView._initial_view`).
- **Log out** (`MainView.on_log_out`, `WebSettings.logout_url`). The entry posts to
  `/_composeui/log-out`, not a link: it runs the app's code, which may ask first, and a GET must not
  change the session. `log_out` only sets `WebMainRenderer.is_logging_out`. A job's callback runs
  on the job's thread as it ends, under the session's lock, so it can set the flag between two
  requests. Each answer that sends the session's pending changes checks it
  (`WebSession.take_log_out`): a post and a fragment send the page to the address with
  `HX-Redirect`, a jobs poll too, and a page's load with a 303. So does Open's answer, whether the
  study opened or not. Save's answer is a file: the page's
  request after it, a jobs poll, checks it. The check clears the flag: a session
  that stays doesn't send its next page away again. After `close`, the page goes there too, and the
  session is dropped as on Exit. The address is the app's own setting, never the request's, and
  `WebSettings` refuses one that isn't a path or an `http` or `https` URL in ASCII: it goes in a
  header. A path that starts with `/\` is refused too: a browser reads it as `//`, another site.
  Without the session, the route sends the page to the address at once. While a job that
  `on_log_out` started runs, and while the flag is set, the route runs no `on_log_out`
  (`WebSession.log_out_clicked`). The flag outlives the job: the job leaves the running set as its
  callback sets the flag, before a request takes it. A second job's `log_out` would set the flag
  in a session that stays, and send the user back to the proxy at their next visit.
  `specs/LogOut.tla` models the flag and these answers.

### Sessions on disk

The store can save sessions to disk: the idle ones with `session_idle`, and those in memory as the
server stops with `session_folder`.

- **Idle sessions on disk** (`session_idle`). The `SessionStore` tracks four states: in memory,
  being saved, on disk, and being restored.

  ![A request during a save waits. The session stays in memory.](../images/web-session.svg)

  1. **Save.** The lifespan's sweep runs `hibernate_idle` in a thread. It saves one idle session
     at a time. `save_to` writes `<id>.partial`, then the store renames the directory to `<id>`.
     If the process crashes before the rename, the next process that reads the directory
     removes the partial one.
  2. **Wait for a save or restore.** A request that finds either operation in progress waits.
     If a request arrives during a save, the store keeps the session in memory and removes the
     saved directory, unless it is in a session folder, where the save stays as a copy. Async
     routes look up sessions that are not ready in the thread pool (`_session_off_loop`).
  3. **Restore.** `get_or_create` decides under the store's lock whether to find, restore, or
     create a session. If there is no room to restore a session, the store refuses the request.
     It does not create a replacement that would take over the old session's cookie. The store
     rebuilds the session outside its lock, and `open_saved` loads the saved state. The session
     gets a new `page_tag`: the counter's ids of the views not in fields start again (see
     [Widget ids](#widget-ids)). When a widget POST sends the old tag, its route responds with
     `HX-Refresh`, and htmx reloads the current page. The old page's link to a CSV export, a
     console's text or a chart image names the old tag, and gets 404. Reload the page to get the
     new link.

  **Lock order.** The sweep calls `WebSession.can_hibernate` with the session's lock held.
  It releases that lock before it takes the store's lock. `_drop_expired` takes the locks in
  the opposite order.

  **Active requests.** `held()` keeps a session in memory during work outside its lock,
  such as reading an upload or streaming a CSV. The session's idle time starts when the last
  such request ends.

  **Save conditions.** A new large-table source prevents a save if the app set it after the
  last `loaded`. The session records these sources after a request that emitted `loaded`,
  including its reactive methods. It also records them after `open_saved`, once
  `session_restored`'s callbacks gave theirs, and after Open.
  The save includes the initial state for comparison with changed code (`code_edits`) only
  when the store uses a `--reload` server's directory or a session folder. Otherwise the same
  code opens the state. A field whose default changes on every build, such as a date, could look
  like a code edit.
- **Sessions in a folder** (`session_folder`, `SessionFolder` in `session.py`, the files in
  `sessionfolder.py`). The store saves into the folder as it does for `session_idle`, and keeps
  the sessions in memory there as the server stops (`keep_all`). It makes no copy of a session
  in memory: a crash loses those, as without a folder. Copies for crashes were tried and left
  out: their uploads, times and places each needed rules of their own.
  - **A folder of its own.** `claim` refuses a folder that holds no `secret-key` but other
    files than a server that stopped as it started leaves (`lock`, `secret-key.partial`): the
    start would remove them. In its own folder too, the store acts only on the names it gives:
    a session's id, with `.partial`, and `uploads/composeui-*`.
  - **A lock for each serving.** `open_folder` locks `lock` (`fcntl.flock`, `msvcrt.locking` on
    Windows) before it reads the folder: a second server would remove the partial saves that
    the first one is writing. The store takes it as it's made, for the key that the cookie's
    middleware needs, and the lifespan takes it again at each start after a stop, reading the
    folder again. A server that fails to be made, e.g. on a missing stylesheet, releases it
    (`close_folder`). The system releases the lock when the process ends, even killed.
    `keep_all` releases it once the job threads of the sessions it closed have ended
    (`Jobs.after_workers`): their uploads, in the folder, go only then, and the next server's
    start would take them for a crash's. On Windows, the release unlocks first: Windows releases
    the lock of a closed file only after a delay.
  - **The key.** `secret-key` holds the cookies' key, written once, beside it, then renamed, with
    mode 0600. An empty key stops the server: it would sign cookies that anyone can make.
    `_SteadySigner.unsign` takes a cookie signed later than its clock, as one a previous
    server signed before the clock stepped back: the key proves it, `max_age` and the session's
    own idle time still end it.
  - **Plain saves.** A folder's saves don't hold the views' initial values (`code_edits` off),
    as hibernation's: that check builds a main view of its own (`build_initial_view`), whose
    fields may start with new values at each build (a date). After an edit of the code, a save
    that no longer fits is dropped.
  - **The stop.** `keep_all` drops the expired sessions first, then saves each live one through
    `can_hibernate`, within `max_saved_sessions` on disk. A place counts once its save is there:
    one that can't be saved leaves it to the next. With no room, it checks `can_hibernate` only
    to log the loss, and a failure of the app's check is logged too. A model that fails to close
    is logged, and the next sessions are still saved.
  - **Times.** Each save holds the clock time of its session's last request (`last-seen`,
    written in the save before it takes its name). The next process turns it into its own
    `time.monotonic`, so a session idle for `session_ttl` while no server ran expires at the
    first request. A clock set back counts as no time passed. One unreadable counts from the
    save's own time, never later than its last use.
  - **A failed wake.** A session whose build fails, the app's code failing maybe for a while,
    goes back on disk for its next request. One whose save fails to open is dropped, there as
    without a folder: its next request starts anew, rather than fail again.
  - **Uploads.** A path field's, an upload view's or a table cell's uploads go to
    `uploads/composeui-*` in the folder, not to the system's temporary folder, which a new
    container or a reboot empties. `_saved_uploads` owns only a directory there, so a save that
    names another one, such as another server's in the temporary folder, never deletes it. A
    session that wakes holds again the upload of each field that its saved path or files name
    in that directory (`_hold_saved_uploads`), under the field's new widget id, so the field's
    next upload removes it. A field on a page not built yet holds it under the id that its
    field's number gives it when the page is built (`FieldIds`). The upload's folder must be
    one made for that kind of field (its widget id's last part), and no other field may name
    it: a path that the user copied from another field, or from a table's cell, would else be
    removed with the field's next upload.
    An upload view whose saved files are elsewhere, or gone, holds none. At start, the store
    removes the directories that no save names: those of the sessions in memory that a crash
    lost. A file arrives in the temporary folder first, and is moved there once whole. The store
    makes the folder's path absolute, so the uploads' paths are too: before Python 3.12,
    `mkdtemp` gives a relative path in a relative folder.

## Pages, tabs, and dialogs

- **The backend's own addresses** are under `/_composeui/` (`INTERNAL_ROUTE`), one `Mount` in
  `create_starlette_app`, and the pages have the rest. So a page can take any other name, and a
  new route of the backend does not take a name from an app's pages. A page's route can't be
  `_composeui` (`check_routes`).
- **Pages and tabs.** The router sends only the shown page. A change on another page is not
  sent: the page brings it once shown, as navigating swaps the router. Tabs send only the shown
  tab's views, and the other panels stay empty. The browser shows the tab picked at once. Then
  the answer to its post fills the tab picked and empties the tab left.
- **A tab's label swapped alone.** A change of a tab's title or badge swaps only its label, a
  `<span>` in the tab. A badge is often a count that a job changes while the user works in the
  tab shown. A swap of the tabs would send that tab's views again, and an answer that left
  before a pick would show the tab left again. A change of a tab's visibility or enabled
  state still swaps the tabs, with their panels.
- **A side list of pages** (`PageNavigation.SIDE_LIST`) is in the sidebar's `<aside>`, which
  the main renderer gives the router to list (`WebSidebarRenderer.listed_router`). A change of a
  page's badge or title swaps only its entry, an `<li>`: a badge is often a count that a job
  changes while the user types in the sidebar's form. A change of a section swaps the whole
  aside, as it moves headings that no entry holds. The browser hides the heading of a section
  whose entries are all hidden (`.cui-page-list` in the stylesheet), so a change of an entry's
  visibility swaps only that entry too. On a phone, `page.js` closes the drawer once a link in
  it is followed, as the page it shows is under the drawer.
- **Links.** A link to a page (`LinkView`, a crumb, a link cell, a toolbar entry) is an `<a>`
  with its page's address, whose htmx post waits for the custom event `cui-follow`
  (`link_attributes`). htmx calls `preventDefault` on each click of an `<a>` it posts from,
  before any filter of its trigger, so a click with Ctrl would never reach the browser.
  `page.js` triggers `cui-follow` on a plain click only, and leaves a click with a key held to
  the browser, as a middle click, which fires no click: a new tab at the address. The post's
  answer pushes the address with its query (`HX-Push-Url`) when the page or the query changed.
  A link's address has no `tab=`: the new tab gets a session of its own. A post from a link
  names its address too, and a link's or a crumb's text: a stale page's link, crumb at the same
  index, or link cell in the same row may no longer go to the same page. The server then swaps
  the view back instead of following it.
- **Pages and tabs built once shown.** As Qt does, the router and the tabs build the views of a
  page or a tab the first time it shows: by an address, a link, a tab picked, or the app's code.
  Each session of an app with many pages then takes less memory, and its first page comes
  sooner. A page or a tab not built has a renderer of its own, without its views. Until it's
  built, it adopts the dialogs inside it, which the app opens whatever is shown, so they follow
  its enabled state. They follow the views around them too, which have no renderer yet: the page
  or the tab keeps these views for each dialog, open or closed
  (`_BuiltWhenShown.child_is_enabled`). So no post acts on a dialog in a disabled container, nor
  on a view in it, as soon as the container is disabled. The browser shows the container's change
  at the dialog's next swap, as no renderer hears the change. A post to a view not built finds no
  widget in the session, and is refused as any unknown widget is.
- **A dialog moved before its page is built.** No renderer hears that the app put a dialog in
  another container, on a page or a tab not built yet. A post to the dialog, or to a view in it,
  thus first checks the views that were around it (`WebRenderer.follow_view`), as does the swap
  of an open dialog, once for all its widgets. If the dialog is no longer there, a walk of the
  app's views finds its new place, and the page not built that holds it now takes it over
  (`_BuiltWhenShown._hand_over`). So does the build of the page that the dialog left, whichever
  page the user shows first.
- **A dialog replaced before its page is built.** The app can also replace a dialog there, or
  delete its record: the walk then finds it nowhere, and the page keeps it. A post to it, or to a
  view in it, asks the page whether it still holds it (`_BuiltWhenShown.holds`), and is refused
  with 400. The app may put the dialog back meanwhile: it takes posts again. The build drops a
  dialog gone as a list drops a record's (`_forget`): its answer deletes the dialog from the
  browser's page, and adds the new one. A later view that holds the dropped dialog registers it
  again as it renders it (`WebRenderer.render`), under the same id.
- **Dialogs** render at the end of the page, outside the shown page's slot: a page not shown
  is not sent, and would take them with it. The browser opens a modal `<dialog>` only from a
  script: `page.js` opens each one swapped in shown, once. A button closes its dialog in the
  browser first, so the focus returns where it was, then posts its answer. The server swaps it
  closed.
- **A view that fills the window** (`FILL`) is in a box of its own (`.cui-fill`, see
  `_column_html`), which a swap of the view leaves in place. The stylesheet gives the window
  its height through `:has(.cui-fill)`: each element from `#app` down to the box is a column
  that grows, whatever the page shown, as navigating swaps only the router. A tab or a pane
  gets a box only in a view that fills (`WebRenderer.fills`), so the page grows only for a box
  that it can fill: a tab's field with `FILL`, in tabs that don't fill, gets none. Its view
  still checks the field (`filled_view`), as on the other backends. The box keeps 16rem, and
  the page scrolls when less room is left. Tabs that fill, whose shown tab holds a view that
  fills, have the boxes down to that view's own box as tall as their content instead: the
  view keeps its 16rem under the tab bar, inside the page's card. A splitter that fills keeps
  its 16rem in the box of its panes, which can query the splitter's width: stacked, in a
  narrow splitter, each pane that fills keeps 16rem and the boxes around them grow with them.
  A `VerticalView` that fills gives its view a box too, and a `HorizontalView` that fills marks
  the cell of each view that fills (`data-fill`), as tall as the row and at least 16rem. Their
  boxes are as tall as their content too: a row's views that don't fill, or its cells stacked
  on a narrow screen, make the page scroll rather than overflow the card. The view at the end
  of the boxes scrolls on its own (`min-height: 0`), so a long log never grows the page.
  A `Fill` writes its least height in the style of the view's box or cell, marked
  `data-fill-minimum`. That replaces the 16rem, and also the `min-height: auto` of a box as tall
  as its content: such a box starts from its content's height and doesn't shrink
  (`flex: 1 0 auto`), so it is at least as tall as both.
- **An enlarged view** (`can_enlarge`) is enlarged by the browser alone: the server never knows it,
  and sends the view as it does in its place. `page.js` makes the view's element a manual popover
  (`showPopover`), in the top layer, over the whole window (`[data-enlarged]` in the stylesheet). A
  `fixed` element would stay under a later sibling with a `z-index`, such as the sticky header. The
  view never leaves its parent, so a swap of the view, or of a view around it, still finds it. An
  empty box of the view's size takes its place, so the page keeps its layout and its scroll
  position. At each swap (`htmx:afterSwap`, `htmx:oobAfterSwap`), and once it settled, `page.js`
  finds the enlarged view again by its id. It enlarges the element swapped in its place, or puts the
  view back when it is gone, in a hidden view, or no longer `data-enlargeable`. Escape puts the view
  back, unless the event comes from a text field, a list, a dialog, or another popover, such as a
  table's search that empties its text.

### Pages freed and built again

A session keeps the widgets of the last pages that each router showed, three by default
(`WebSettings.kept_pages`). It frees the renderers of the others, and builds them again from their
views as the page shows. The views stay, with their values, signals and connections. A freed page is
in the state of a page not built yet, with three things more: its ids are taken
([Widget ids](#widget-ids)), a post to one of them reloads the tab, and some renderers left a state.

- **When.** As an answer goes out: `WebSession._settle_pages`, before the fragments are rendered.
  The page that the browser shows until then stays, though a click's callback went through other
  pages (`WebRouterRenderer.note_answered`): its posts may be on their way. Nothing is freed while
  another request holds the session outside its lock (`WebSession.held`), such as an upload that
  arrives: it may name one of the widgets. A later answer frees them.
- **What stays.** The dialogs of the page, which the app opens whatever is shown, the views that
  another page or the window shows too, and the toolbar entries of a router inside the page. Two
  renderers then adopted the view (`RenderTarget.shared`), and the one left keeps it.
- **The renderers go at once,** not when the garbage collector of the server runs, which may be
  much later. Nothing holds a renderer but its view, its parent, its children and the session, and
  the free breaks each of these links (`leave_children`, `_drop_renderer`, `RenderTarget.free`). So
  a renderer must not be in a reference cycle of its own: it keeps no closure over itself, such as
  a nested function in its `_refresh_dispatcher`.
- **A post to a widget freed.** Another tab of the session may still show the page. Its event, its
  upload or its fragment's refresh gets a reload (`FreedWidgetError`, `ReloadReason.OUTDATED`), and
  the page that comes back says that the action was lost. A Save action says that nothing was
  saved. A link, such as a table's CSV, gets 404, as htmx doesn't read its answer.
- **What a renderer keeps.** A renderer's state that its view doesn't hold goes with it, but for
  what `WebRenderer.kept_state` returns: the next renderer of the view takes it in
  `restore_state`, if the page still holds the view. [Add a widget](extending.md#add-a-widget) says
  when to write the two. They hold what the user would lose: the filter being written in a table's
  bar with its error, the cell being edited, the server's files being browsed, the window of a
  large table. They also hold the numbers that the browser compares with those it kept: a chart's
  region and the opening of a row's menu. Two results long to make again stay too: the colored
  text of a `TextEditorView`, and what the server made of a mesh (`_MeshResults`), if the view
  still shows the same mesh. A page with a read-only text of 216 KiB then shows again in about 25 ms
  rather than 460, for 0.7 MiB kept, and one with a mesh of 216,000 cells and a field in 5 ms rather
  than 110, for 3.5 MiB. They stay in their session: results shared between the sessions would
  outlive the one whose data they show. The text last posted from a field isn't kept: a text that
  the field can't read, typed again after the page came back, emits `text_changed` again.
- **A `kept_state` that raises doesn't stop the free,** which would fail the answer and leave half
  of the page's widgets. The error of one, such as another package's, is logged, and its state is
  lost.
- **A cell being edited, after New or Open.** On a page freed, it closes. On a page kept, it stays
  open if the new rows equal the old ones.
- **An upload whose field is gone.** The app can replace a file field while its page is freed. The
  session keeps the field's upload until the page shows again, or until the session ends, as for
  a record that a list removed.
- **The counts of rows are the view's.** A post names a row by its place in the rows of a version,
  and `tables.js` keeps where the user scrolled for a version (see
  [Tables on the web](#tables-on-the-web)). The rows can change while the page is freed, with no
  renderer to count it. So the view counts the changes (`_rows_version`), as a console counts the
  lines it showed (`_mark_shows`). The same rows have the same version after a build, and the table
  goes back where the user scrolled it. Other rows never have an older version, whose posts are
  refused.
- **A build that raises** leaves the page freed: its ids and the states kept wait for the next one.

`test_an_example_s_pages_show_the_same_once_freed_and_built_again` compares each page of the
examples, built again, with the same page of a session that frees nothing. It finds a renderer whose
state is lost, or that stays in memory.

## The header, icons, and images

- **Header.** A web app's header, not a desktop menu bar: File's New, Open, and Save are buttons
  of their own (Save As and Exit left out). Any other menu is a drop-down under its title, marked
  with a chevron so it reads apart from the buttons. A `ToolBar`'s buttons go before the menus.
  So do a `Ribbon`'s tabs, each a drop-down too: large buttons would take the height of the page
  on a phone. A group of the ribbon that shows or hides swaps its whole tab, which draws the
  lines between the groups shown.
  A drop-down is as wide as its longest item, the shortcut a faded hint beside it. On a phone,
  the buttons with an icon keep only their icon, and the app's title is cut short. So the header
  holds on one line. The pages' toolbar has a row of its own.
- **A `ThemeMenu` draws nothing.** The header's own Theme menu offers the same choice, and the
  browser applies it before the body renders, so a reload never shows the other theme first.
  The server never learns the choice: `WebThemeMenuRenderer` ignores `scheme`, and refuses a post
  that names one of its actions (`passes_events`).
- **The header's Theme menu in a new language.** The answer that changes the language swaps its
  button and the texts of its options (`hx-swap-oob="innerHTML"`), not the options: `page.js`
  marks the choice on them (`aria-pressed`), and the server doesn't know it.
- **A button with a menu.** A `MenuButtonView` is the header's drop-down in a page: its entries
  are the menu items that `WebActionRenderer` draws, and its renderer adopts them, so the server
  refuses an entry of a disabled or hidden button. daisyUI's drop-down opens from the button's
  left edge and never flips, and the renderer doesn't know where the row puts the button. So
  `page.js` measures the list each time it opens (`data-fit-dropdown`), and opens it from the
  button's right edge instead where the window is too narrow, as at a row's end on a phone.
- **A drop-down list's open list.** The open list of a `MultiComboBoxView`, and of a
  `ComboBoxView` with a search, is as wide as its choices (`w-max`), never narrower than the
  closed list and never wider than the window. The closed list can be narrower than its choices:
  in a row without shares, it is as wide as its summary. Its list uses `data-fit-dropdown` too.
  A list wider than its closed list can go past the window's left edge when it opens from the
  right edge: then `page.js` moves it left from the left edge only as far as the window needs.
- **Notification.** The main view's `notification` is drawn above the page's views
  (`data-cui="card"`), not with them: it isn't the page's content. It is sticky below the header,
  so a long page doesn't scroll it away. Its close button posts the number of the message it
  shows (`NotificationBar.number`): a job's callback can replace the message before the page
  shows the new one, and a close of the old one must not close a message that the user never
  saw. The same message shown again keeps its number. An information fetches the bar again after
  its timeout, as the status bar does.
- **Status bar zones.** The main view draws its `StatusZones` beside the status bar's footer, in a
  line that holds both (`data-cui="status_line"`), not in the footer. A message, and its fetch
  after the timeout, swap the footer alone: a swap of the zones would restart the animation of a
  progress bar of unknown length. The footer is a live region (`aria-live`), so a screen reader
  would also read out a duration in it at each change.
- **Icons.** An action's `icon` is a file path, as Qt reads it: `icons.py` serves the file at
  `/_composeui/icon/<digest><suffix>`, an address naming its content, cached for good. Only
  image files that a view has named are served, and `icon` is never loaded from a study, so no
  request can name a file. An SVG is drawn as a CSS mask in the text's color, so it follows the
  theme like the built-in New, Open, and Save icons. Another image shows as it is.
- **Images.** An `ImageView` has its own route, `/_composeui/widget/{id}/picture`, that answers
  its session only: an image can be private, so it stays out of the process's registry of icons. A
  `data:` address would send it again with each swap. The address names the content by its digest,
  so a browser can keep it, and an older digest answers 404, never another image. The route serves
  only what starts as an image, as an app may set a path that a user typed. `image` is never
  loaded from a study, as `icon` is not.
- **Drawings.** A `DrawingView` is SVG that the server makes from validated shapes, with no
  script. The element keeps the proportions of `bounds`, so a percentage of it places a point.
  Each shape is in a nested `<svg>` with a `viewBox`, which clips it to `bounds`, and its stroke
  does not scale. A text, an arrow head, and a dimension's ticks stand at a percentage and are sized
  in pixels, so they keep their size. They stay outside the nested `<svg>`: a text near the edge
  is not cut. Only the browser knows the scale on the page, so an arrow's line stops inside its head
  by a length computed at the largest size that the view can have. A hatch's `<pattern>` in the
  `viewBox` would scale with the drawing: it is in pixels instead, on a rectangle over the whole
  drawing. A `<clipPath>` in shares of that rectangle (`objectBoundingBox`) cuts it to the shape.
  A `<mask>` that holds the shape in a nested `viewBox` paints about ten times slower.
- **An app's look.** A `WebStyle`'s theme is a stylesheet that `style.py` writes as the server
  starts, served at `/_composeui/style/theme.css` by its digest, as the page's policy refuses a
  `<style>` element. It sets daisyUI's variables under the selectors of ComposeUI's own themes in
  `css/app.css` and loads after it, so it wins by order, not by a new theme name. So the Theme
  menu, the browser's preference and a chart's image (`data-theme="composeui"` in `charts.js`)
  need no change. The app's stylesheets are read and checked once, there too: an `@import` or a
  `url(...)` that the folder doesn't serve stops the server, as the browser would drop it without
  an error. The folder's route serves only stylesheets, fonts and images, never a hidden file or
  one out of the folder. The stylesheets' addresses name no digest, and the route answers
  `no-cache`: a file edited while the server runs shows at the next page, unchecked until the
  server starts again. Each part of the page carries a `data-cui`, its renderer's `_role` for a
  widget, set by `_root_attributes`: the hooks that an app's stylesheet selects, which stay when
  the classes change. The contrast
  check judges only the pairs that a palette sets: ComposeUI's own light palette has four pairs
  below 4.5:1 (secondary, info, success and error).
- **By design:** `Menu.is_visible` is ignored (a drop-down is always shown). An action's `data`
  is not displayed. Ctrl shortcuts become Alt+Shift. An unknown page address is a 404, not a
  redirect: browsers ask for addresses of their own, like `/favicon.ico`.

## Testing the web backend

Tests drive the examples over HTTP with Starlette's `TestClient`, in `tests/webcore/`: a module
per family of `_renderers/` or per other module of `webcore`. The clients ask for `127.0.0.1`
(`LOCAL_SERVER` in `tests/webcore/support.py`): the server refuses the client's own name,
`testserver`. `tests/conftest.py` removes `COMPOSEUI_ALLOWED_HOSTS`, which a shell may set.
The behavior that only a browser
shows (the caret, shortcuts, the `aria-invalid` sync, the offline page, history, opening
dialogs) is in `tests/test_browser.py` (`make browser-test`).
