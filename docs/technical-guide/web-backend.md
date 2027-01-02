# Design of the web backend

This page explains how `composeui.webcore` handles requests, updates the browser, draws tables, and
names widgets, and how its tests run. Other pages explain [the sessions](web-sessions.md),
[the page's scripts](web-scripts.md), [the mesh view](web-mesh-view.md), and
[pages, dialogs, and the header](web-pages-and-header.md). The user guide's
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
2. **The middleware checks the request.** `create_starlette_app` in `webapplication.py` adds the
   middleware. `SecurityHeadersMiddleware` (`headers.py`) adds the security headers to every
   response. `HostCheckMiddleware` (`hosts.py`) refuses a request whose `Host` names another server
   than `localhost`, an IP address, or a name of `allowed_hosts` (DNS rebinding). It lets every IP
   address through: the attack needs a name that the attacker's site owns, and points it at the
   server once the page is loaded. So a server opened at its address, on its computer or on a
   network, needs no list. `BodySizeLimitMiddleware` (`limits.py`) refuses a body that is too large.
   `SameOriginMiddleware` (`origin.py`) refuses a request from another origin. `StalePageMiddleware`
   (`stale.py`) reloads a page of an older version whose address is gone (see
   [Reloaded pages](web-sessions.md#reloaded-pages)). With `user_header`, `UserHeaderMiddleware`
   (`users.py`) refuses a request that doesn't name exactly one user (403). `_SessionMiddleware`,
   Starlette's `SessionMiddleware` with a signer of its own, reads the signed session cookie,
   and decides when an answer sets it (see
   [Cookies and the browser](web-sessions.md#cookies-and-the-browser)).
   `_GZipMiddleware` compresses the answers, except the files of a download, which go as they are,
   and the static files, which come compressed once (`CompressedStaticFiles`).
3. **The route finds the session.** `widget_event` (`routes.py`) gets the session from the
   cookie's id. When the session is gone, or did not serve the page, the response has
   `HX-Refresh`. The page reloads, with the cookie's session or a new one. Otherwise, the
   route calls `WebSession.handle_event` in a thread: the app's callbacks are synchronous
   code, and must not block the event loop.
4. **The session dispatches the event.** `handle_event` finds the renderer by its id in the
   session's own `renderers`, with `_acting`. An id of another session is not found. `_acting`
   refuses a widget that the page doesn't let act: disabled or hidden, such as by a job since the
   page showed it (`takes_events`). Every post that acts finds its widget with `_acting`: an event,
   a file, Open and Save. A request that only reads, such as a table's CSV, uses `_widget`. A
   widget of a page freed since raises `FreedWidgetError`: the tab reloads (see
   [Pages freed and built again](web-pages-and-header.md#pages-freed-and-built-again)). When a
   callback raises `DatabaseVersionError`, `outdated_database` answers with the notification and
   what else changed. `HX-Reswap: none` leaves the element that asked as it is. A page that can't
   load gets a notice page. An answer leaves out a table that can't read its rows (`_render`).
   `_respond` takes the session's lock and opens `collect_dirty()`, a set of dirty renderers for
   this request. Then it calls `WebButtonRenderer.dispatch`, which refuses the click when the
   button is disabled.
5. **The signal runs the callback.** `dispatch` emits `clicked`. The callback sets
   `label.text = "Done"`.
6. **The label's renderer becomes dirty.** `notify_renderer`, the `on_setattr` hook of every
   view field, calls the renderer's `refresh_attribute("text", ...)`. The handler in the
   `_refresh_dispatcher` of `WebLabelRenderer` is `_mark_dirty`. It only adds the renderer to
   the dirty set: the renderer renders nothing yet.
7. **The session renders the dirty fragments.** `_respond` adds the renderers that a thread changed
   since the last response (`take_pending`) to the dirty ones. `render_dirty` calls
   `to_html(oob=True)` on each, which adds `hx-swap-oob="true"` to the root element. It drops a
   fragment that another dirty fragment contains, else htmx would swap it twice. When a `to_html`
   raises, the request fails once the others are drawn, and the next response brings them all. The
   next response leaves out a renderer that raises again, and tells the user once. Each later event
   draws it again until it succeeds, but a poll does so only when it changed (`_render_changes`).
8. **The session adds the page's fragments.** When the event changed the main view's title,
   language, or running jobs, `_respond` adds their fragments too. When the browser's
   address no longer matches what the page shows, `_respond` also returns the new address. The
   session keeps the route, the query and the state of the views of that address (`_moved_to`):
   so a page that a thread opened since the last response goes in the history too.
9. **The route responds.** `_widget_response` sends the fragments as HTML. After a navigation,
   to another page or to the same one with another query, it adds `HX-Push-Url`, which puts the
   address in the browser's history (`HX-Replace-Url` with `replace`). When only the
   [views](web-pages-and-header.md#pages-tabs-and-dialogs) of the address changed, by the user or
   the app, it adds `X-ComposeUI-Address`. When the app closed (the Exit action), it drops the
   session and responds with `HX-Redirect` to `/`.
10. **htmx swaps the fragments.** htmx puts each `hx-swap-oob` fragment in place of the element
    with the same id. The label shows "Done". The button stays as it is.

When the app has [reactive methods](architecture.md#reactive-methods), they run once `dispatch`
returns, in the batch that `_respond` opens around it, and before step 7. The fields that they set
mark their renderers dirty, as in step 6, so their fragments go out in the same response.

The other routes follow the same steps. `widget_file` gives an upload to the session in place of
a form. `jobs_poll` runs no event: its response sends the changes that the threads made, with
`HX-Push-Url` when they opened another page, such as a job's `finished` callback, or
`X-ComposeUI-Address` when they only changed views of the address.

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
  base's module. `changes.py` collects the renderers that a request changes (`collect_dirty`),
  `chartpoints.py` thins a chart's long lines and finds which of its points changed, and
  `rendertarget.py` holds a session's view tree and its lock (`RenderTarget`).
- **No code in the markup.** The page's `Content-Security-Policy` (`headers.py`) runs script
  files only, and `page.js` gives htmx functions that run nothing (`NoCode`): no inline handler,
  `hx-on`, `js:` value, or trigger filter. A renderer marks its element (`data-post-event`,
  `data-close-dialog`, ...) or triggers on a custom event (`enter-key`, `escape-key`, `activate`,
  `typed`), and the page's scripts do the rest (see [The page's scripts](web-scripts.md)).
- **Compressed answers.** `_GZipMiddleware` compresses the answers, such as the pages, the
  fragments, and the surfaces and fields of the meshes, at gzip level 1. On a page of 8 charts of
  4,000 points, level 6 took 3.5 times as long, and level 1 sends 3% more bytes (20% at 1,000
  points). The extra bytes cost only their own session; below 128 KiB, the time costs every session.
  A thread compresses a body of 128 KiB or more, or such a piece of an answer sent in pieces. The
  event loop, which every session shares, compresses a smaller one. Starlette does it since 1.4. No
  such version runs on Python 3.9, where `_ThreadGZipResponder` does the same.
- **Compressed bytes not kept.** A browser keeps the answers that are long to compress, such as a
  mesh's surface, and doesn't ask for them again. Only a cache shared between sessions would save
  work, and the library doesn't decide that sessions share the app's data. The downloads aren't
  compressed (see [Downloads on the web](web-file-transfers.md#downloads-on-the-web)), and the
  static files come compressed once (see
  [How the scripts load](web-scripts.md#how-the-scripts-load)).
- **Hidden fragments keep their id.** A hidden fragment's root keeps its id (`hidden`
  attribute), so a later swap has a target. A form row's label, field and message hide each on their
  own. Once all three are hidden, a rule of `app.css` hides the row (`data-cui="row"`) and its cell
  in a row or a grid (`cui-cell`), which would otherwise leave a gap.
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
  `render_dirty` returns out-of-band (OOB) swaps for their fragments that are in the page, even if
  they are hidden. It omits a fragment if another swap already includes it. It looks for the other
  fragments' ids only in a fragment with an `id="` besides its own. `hx-swap="none"` prevents the
  normal swap, but an OOB swap can still replace the sender. A text field handles a user edit inside
  `taking_text()` to avoid replacing the field while the user types. If the user leaves a number or
  date field on a text that the field can't read, the text stays, and the view refuses it.
- **What the page shows.** The session records the language, the app's name in the header, the title
  of the browser's tab and the jobs' poller as the page last got them (`_page_parts`), and the
  page's address (`_address`). Each answer sends those that changed since: an event's, a jobs
  poll's and a widget's fragment's alike. After a lost answer, the session sends the language, both
  titles and the poller again, and the address if a lost answer gave the last one ("An answer that
  is lost, or that comes after the wait" in [Sessions on the web](web-sessions.md)). Code can
  change them between two requests, such as a job's callback, or in a request whose answer is a
  file, such as Save's action. A comparison with the state at the
  request's start would miss those changes.
  `test_a_page_shows_what_its_request_changed_whatever_the_route` follows the answer of each route
  that acts, as htmx does.
- **A swap that settles at once.** htmx inserts a fragment, then settles the swap 1 ms later by
  default: only then does it bind the fragment's `hx-post`. A click or a key in between is lost.
  `defaultSettleDelay` is 0 in `htmx-config` (`page.py`), so the swap settles in the task that
  inserts the fragment, and no event of the user's comes in between. The page's `MutationObserver`
  runs after that task, on a fragment that is bound. With a delay of 0, htmx doesn't look for the
  element that each new one replaces to animate the change, a search that costs much in a long
  table. CSS can't animate a fragment from the old one's classes to its own. htmx focuses an
  `autofocus` button of a dialog as the swap settles, before `page.js` opens the dialog. The browser
  then computes the closed dialog's style, from which daisyUI would zoom its box in: the stylesheet
  opens the box without a transition.
- **The parts of an answer are swapped together.** htmx finds the place of every `hx-swap-oob`
  fragment of an answer, then swaps them all in one task. It fires `htmx:before:swap` once per
  answer. `page.js` then fires an event of its own for each fragment (`BEFORE_PART`), which its
  other scripts listen to: a listener can change the fragment, or refuse it with `preventDefault`.
  Once all are swapped, and before the `MutationObserver` runs, it fires `PARTS_SWAPPED`. A fragment
  can't name an element that the same answer adds: htmx finds no place for it, and drops it without
  a word. So a `ListView` sends the new items side by side in one fragment. htmx swaps the
  `hx-swap-oob` fragments of an error too, which `page.js` refuses.
- **The requests go through `XMLHttpRequest`.** htmx sends with `fetch`, and takes another
  function in `ctx.fetch`. `page.js` gives one that sends with `XMLHttpRequest`: `fetch` doesn't
  tell how much of a file has left, which the dialog of a long Open shows. The answer's order also
  needs to know when each part of an answer comes. `page.js` gives htmx an answer in its turn only
  (see [Sessions on the web](web-sessions.md)). Its `Response` has its text already, so htmx shows
  it in the same task, and no click or other answer comes between. A `swap:` or `settle:` delay in
  an `hx-swap`, a view transition or an `hx-confirm` would end that: use none.
- **Each click leaves at once.** htmx sends one request at a time per element: it holds the second
  of two clicks until the answer to the first, and drops the third. A click elsewhere, such as on a
  table's row, would leave before the one held, which would then act on that later row. htmx keeps
  the requests that wait on the element that sends, so `page.js` gives each post an element of its
  own (`ctx.sourceElement`, in `htmx:config:request`). The server handles the posts in the order
  that they leave (see [Sessions on the web](web-sessions.md)). A `GET`, such as a poll, keeps
  htmx's queue. So does an element with an `hx-sync`: the searches of a tree and of a list of
  choices use `this:queue last`, as only their last text counts. A table's search posts as a text
  field does (see [The page's scripts](web-scripts.md#listeners-tables-and-types)).
  `this:queue last` is also on the file inputs of Open and of a `PickFileAction`. The server takes a
  file once it is received: a small file, chosen while a large one is on its way, would come first,
  and the large one would replace it. The button of a file's field or cell takes no click while its
  file goes, also once another answer draws it again.
- **An element replaced before its answer.** A click on a table's row can draw the table again
  before the answer to an earlier click on another row. htmx shows nothing of an answer whose target
  left the page, its `hx-swap-oob` fragments included. For such an answer, `page.js` gives htmx the
  page's `<body>` as the target. The element that asked for itself, such as the status bar, is found
  by its id.
- **Requests to the app's own server only.** htmx leaves this check to `fetch`, and `XMLHttpRequest`
  has none: `page.js` refuses a request to another origin before it leaves.
- **A post holds only what its element asks for.** htmx adds to a post every named field inside
  its element. The Escape of a dialog, or the border of a splitter, would then send the texts typed
  there, a password included. `page.js` keeps the element's own values (`hx-vals`, or those given to
  `htmx.ajax`). A field, a button, a form and an element with an `hx-include` post as htmx does.
- **A fixed element after `<body>`.** At each swap, htmx adds an element after `<body>`, then
  removes it. `<body>` stops being the last child, then is again. Each time, Chromium computes the
  style of every field of the page again, for the rules with a `:last-child`: 2,000 elements for a
  click in a page of 160 rows, not 80. `page.js` puts an element there for good.
- **No time limit.** htmx stops a request after 60 s by default. A large file or a slow callback can
  take longer, and the server would still handle the post: `defaultTimeout` is 0.
- **A click on a button drawn again.** A press of the mouse lasts about 0.1 s. When an answer
  replaces the button, the check box or the row pressed meanwhile, the browser sends no click.
  `page.js` then sends one to the element of the same id, if it is enabled and the mouse is still
  over it. It sends the second click of a double click in the same way. A press on a check box's
  text counts as one on its box, which it finds by the id of its field when it has none. In a table
  or a tree, an id is a place: the script sends the click only while the rows have the same version,
  or while the place holds the node of the same path.
- **A key held down.** A key repeats about 30 times a second. A key that acts, such as Enter, F2 or
  a menu's shortcut, then acts once. In a `<textarea>`, Enter still breaks each line, and in the
  search of a console or a text editor, it still goes to each match. A key that changes a value,
  such as an arrow on tabs, on radio buttons, on a splitter's border or on a map, posts its first
  change. It posts the last one when the user releases the key or presses the mouse or another key,
  or when the window loses the focus (`onceReleased` in `page.js`): so before the click that
  follows.
- **Changes from threads.** `call_on_main_thread` runs its callback under the session's lock,
  and keeps what it changed in the session's `pending`. They are sent with the next event's
  response or fetch (a full page drops them). While the main view's jobs run, the page's
  `cui-jobs` poller fetches `/_composeui/jobs` again and again, which brings them. During a long
  job, and while the page follows other sessions, a stream tells it when to ask instead (below).
  A response whose event starts jobs swaps the poller in. Once they end, the answer of the next
  poll brings one that asks nothing.
- **A wait that would never end.** A job in a transaction that hands over a callback waits for the
  session's lock. The thread with that lock, a request's or another job's in its callback, can wait
  for the database. `call_in_session` notes the first wait (`waiting_for_page`). Every 50 ms, a
  thread that waits for the database (`Turns`, in `core/_turns.py`) looks at what the database's
  holder waits for, another database or the lock of a session, then at what the holder of that waits
  for, and so on. `PageLock` tells which thread has a session's lock. The thread raises
  `EndlessWaitError` when it finds the session's lock that it holds itself, for example when two
  pages wait for the `shared` databases of each other's jobs. So a wait that ends, however long,
  never raises. Threads that wait only for each other's databases still block, also when one has a
  page: the app must take its databases in the same order. `Turns` gives the database to the threads
  in the order they came: a `threading.RLock` puts a thread that stops waiting to look behind the
  others. New and Open drop the jobs first: these stop waiting for the page, and New and Open wait
  for their transactions to end. A callback of that drop can start another job, which could take the
  database first: New and Open drop it too, and emit its end once the study is new or open
  (`Jobs._replacing_study`). Only the database is checked: Python doesn't say which thread sets an
  `Event`.
- **When the page asks.** `jobs_poll_delay` gives the poller the shortest wait that a job or a task
  needs (`Jobs._display_waits`). A running job's wait is its task's `DisplayDelay`, from the start
  of its function: 50 ms, then half of the time since the start, up to 300 ms by default. So a
  result shows late by half of the run's time or 50 ms, whichever is more, and never by more than
  300 ms, plus the request. A long run costs about 5 polls more than one poll every 300 ms does, and
  fewer once a stream tells the page when to ask (below). A job that the user doesn't start, but the
  end of another job, a repeating task's timer or another session's write (`_without_the_user`),
  counts from the last job that the user started. Else runs of 0.1 s that follow each other would
  each start again from 50 ms: 18 polls per second, not 3. The response to the click that starts a
  job swaps the poller in, so the page doesn't wait out the delay under way.
- **Polls after a Stop.** From a job's cancel, its wait is also at most the time since the cancel,
  between 50 and 300 ms (`_DELAY_AFTER_CANCEL`), whatever its `DisplayDelay`. A process that ends at
  once is most often over before the first of these polls: `Job.run_program` and
  `Job.call_in_process` see the cancel within 50 ms.
- **A poller waits for the poll under way.** When a response brings a poller while the one shown is
  asking, `page.js` swaps the new one in only once the answer came, or failed. Two polls under way
  would ask for the same changes twice. Of the new poller and that answer's own, the one that asks
  sooner stays, as either can be the older. The poll that follows a Save waits in the same way.
  Between two polls too, a response's poller replaces the one shown only if it asks sooner: a poll
  too soon costs one request, and its answer brings the right wait. After a poll without an answer,
  or with an error (4xx or 5xx), the page asks again 2 s later at most. The polls that ask for a
  lost answer wait in the same way ("When the page asks" in [Sessions on the web](web-sessions.md)).
- **Other sessions' changes.** A session whose model holds a `shared` database that sessions write
  to follows the other sessions' writes (`Jobs.follows_others`). A write only counts itself, per
  table, in the shared store: it calls no code of another session, and takes no other session's
  lock, so its cost doesn't grow with the sessions. Each session compares the counts with those it
  saw, under its own lock, at each event (`_respond`), poll and full page (`_catch_up`), and emits
  the `changed` of each table that moved, once. It does so in a batch of its own, before the
  event's, so that a [study](../user-guide/core-concepts.md#studies) without unsaved changes stays
  so (`Jobs._keep_saved`). This reads the whole study twice, but only when a callback changes a
  field of the study (see ["View state"](architecture.md#view-state)). A `SourceTableView` that
  shows the other session's rows changes none, nor does a `LabelView`'s text. New `rows` of a
  `TableView`, or new `series` of a chart, do. Qt and Textual do the same on a timer of
  `FOLLOW_SECONDS`. While no job runs and no task repeats, its poller fetches
  `/_composeui/jobs?follow` every `FOLLOW_POLL_MS`, or once the stream tells it (`follows_only`).
  This fetch isn't the user's. It takes the session with `SessionStore.peek`, which neither wakes a
  [session on disk](web-sessions.md#sessions-on-disk) nor counts as a use, and counts a use
  (`visit`) only if `MainView.keeps_live` says so. Without its session in memory, or for a page of
  an older session, the answer replaces the poller with a notice that asks nothing
  (`follow_stopped_response`): the session went to disk or ended without the user, who would
  otherwise trust a page that no longer changes. Its link reloads the page, and the next click opens
  the session as any other request does. The notice is in the server's language, not the session's:
  no session answers it. These fetches stay out of uvicorn's access log (`_is_logged`), as a
  `--reload` server's pages' asks do.
- **A stream that says when to ask.** `GET /_composeui/events` stays open, and says that something
  changed (`push.py`). It carries no content: the page then asks `/_composeui/jobs` as usual. So the
  order of the answers, the lost answers and the failed posts need no other rule. See
  [The stream of an open page](#the-stream-of-an-open-page).
- **Repeating tasks.** Between two runs of a task with `every`, no job runs. One thread of the
  process (`_Timer` in `core/jobs.py`) keeps the next runs of every session in a heap, by the time
  they are due, and posts each one to its session. The post runs in a short thread of its own, as it
  waits for the session's lock, which a long request can hold: the other sessions' runs don't wait
  behind it. While a task only waits, the poller fetches once each `every`, or each `longest` of its
  `DisplayDelay` if that is longer. A session that only waits for a task's next run can
  [hibernate](web-sessions.md#sessions-on-disk): the timer isn't in its saved state, but waking
  opens the study again, which emits `loaded`, and the app's callback starts the task again. A
  session that ends or hibernates leaves its next run in the timer: the run's post finds the session
  ended (`has_ended`) and starts nothing.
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
  `BEFORE_PART`, and sets it on the new element of the same id at `PARTS_SWAPPED`,
  if the attribute's value, a key, is the same. The page compares the keys, not the renderer:
  a renderer can render a part twice for one answer, once alone and once in its container, and
  one session serves several tabs.
- **A drop-down list swapped while open.** When the app updates a multi-combobox, the response
  replaces the entire control.
  Each box has an id made from its key, so htmx gives it the focus back. But the dropdown is
  open only while the focus is in it, and a closed one's boxes take no focus. So `page.js` keeps
  the new element open with `dropdown-open` until the swap settles: htmx gives the focus back
  before. The swapped element can also be a view around the dropdown, such as an expander whose
  title changed. htmx fires `htmx:after:settle` on the swapped element, not on those inside it. So
  `page.js` takes `dropdown-open` off each dropdown that it kept open, the swapped element or one
  inside it.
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

### The stream of an open page

- **Which pages have one.** The poller asks for a stream (`data-stream`) while other sessions'
  writes reach the session, or once a job has run for 2 s (`wants_stream`). A shorter job is over
  after about ten requests. Between two runs of a repeating task, a page that doesn't follow other
  sessions asks by itself.
- **What it says.** Three server-sent events: `stream-opened`, `stream-changed`, and `stream-beat`
  every 15 s, which only says that the stream works. htmx's `hx-sse` extension reads them.
  `page.js` loads it with the first stream, in a `#cui-push` element after `<body>`.
- **Who tells it.** A commit on a `shared` database calls `SHARED_WRITES` once, whatever the number
  of sessions: the event loop then tells the streams, one every 2.5 ms, so that 1,000 pages ask over
  2.5 s, not together. `call_in_session` tells those of its session after a job's callback
  (`RenderTarget.watchers`), and so does the end of the session.
- **How often.** While the writes go on, a page hears of them every 0.5 s. From 50 pages on, the gap
  grows with their number, for about 100 asks a second in all, up to 2.5 s: a little more than a
  page without a stream, as a message costs too, so that the streams never cost more than the polls.
  Without this, 300 pages took a whole processor. A page hears of its jobs as often as it would ask
  by itself (`Jobs._display_waits`), and of the end of the last one 0.1 s after the message before,
  at most. The end of another one waits 0.3 s at most, whatever the waits of those left
  (`Jobs._ended`).
- **When the page asks.** Once the first message came, the server's pollers wait for the stream
  instead of their delay. Those that the page makes itself (`data-asks`) still ask. So does any
  poller while the page has something to ask for: a message came since its last ask left (`isTold`),
  or a request got no answer, which the stream can't know (`isMissingAnswer`). An answer can bring a
  server's poller in place of the page's own, which then asks for it. Between two asks, the page
  waits as long as the last one took, up to 300 ms: a page that takes long to draw doesn't keep the
  server busy.
- **When the stream fails.** The page goes on asking by itself until the first message, and again
  once the stream ends or says nothing for 30 s. A proxy that keeps the messages then only costs
  their speed. The page opens another stream 30 s later, then less and less often, up to 5 minutes.
- **The connections of a browser.** Over HTTP/1.1, which uvicorn serves, a browser opens at most 6
  connections to a server, for all its tabs together. The server gives 3 streams to a browser. It
  gives 1,000 in all, or half of the files that its process can open if that is less: each takes
  one, and a server without one left answers nobody. The others get a 204, and their pages ask by
  themselves. A hidden tab closes its stream: it asks by itself, for the message of a job that ends.
- **The session isn't kept.** A stream holds its session weakly. At each beat, it counts a use of
  the session only if the page's own asks would (`WebSession.needs_stream`), and ends if nothing
  needs it any more. It ends after an hour too: the asks that follow renew the cookie. With a short
  `session_idle` or cookie, both come sooner (`PageStreams.for_ends`).
- **The memory.** The stream isn't compressed (`_NOT_COMPRESSED`): the compressor of each open page
  would take about 80 KiB. An open stream takes about 37 KiB, beside several hundred for its
  session.
- **The server's stop.** uvicorn waits for the answers under way, and tells none that it stops.
  While a stream is open, `PageStreams` handles its signals first, to end the streams.

| The page | Poller with a delay | `stream-changed` | The stream ends, or is silent | The tab is hidden |
| --- | --- | --- | --- | --- |
| Asks by itself, no stream | Asks | Cannot happen: no stream | Cannot happen: no stream | Goes on |
| Opens a stream, no message yet | Asks | Cannot happen: `stream-opened` comes first | Goes on, opens another later | Closes it |
| Is told by its stream | Waits for it | Asks, after the ask under way if any | Asks at once, then by itself | Closes it, asks at once, then by itself |
| Is told by its stream, and misses an answer | Asks | Asks | Asks by itself | Closes it, asks by itself |

## Tables on the web

- **A large table's frame.** `WebSourceTableRenderer` draws a window of rows between two filler
  rows (`style` heights, which the policy allows) that give the scroll bar every row's height.
  `tables.js` posts the first row shown once the scroll stops outside the window. Only the
  `<tbody>` comes back (in an `<hx-partial>`, as a table's parts), so the scroll position stays.
  Browsers cap an element's height: past `SOURCE_TABLE_SCROLLED_ROWS`, a filler's row height
  stands for more than one row. The page maps the scroll position through the fillers as drawn,
  and posts the row under the headers with its offset. The server sizes the filler above the
  new window so that this row stays there, the frame's height kept. The page also posts the first
  row that it draws (`drawn`): when the rows sent last never came, the server sends them again.
  The session keeps one window for all its tabs. So when the rows that come do not cover the
  frame, the page posts where it is scrolled to. The frame turns scroll anchoring off
  (`overflow-anchor`): the browser, which follows the row that has the focus as it is swapped,
  would scroll to the end.
  With `shows_row_numbers` False, each row keeps its position as its header, hidden with
  `sr-only`: a screen reader still names the row, and the cell takes no column.
- **A copy of a large table's rows.** Ctrl+C posts `copy`, in order with the clicks before it. For
  at most `SOURCE_TABLE_WINDOW_ROWS` rows, the answer holds their text. For more, it holds an
  address (`data-copy-from`), and `tables.js` fetches the text there. The server reads the rows a
  window at a time and sends a few windows together (`_SENT_CHUNKS`), as for Export CSV. The
  browser alone holds the whole text, which the clipboard needs. When the text does not come
  whole, the clipboard keeps what it had.
- **A large table's new rows.** A new sort, search, filter or source swaps the whole frame, back
  at the top. New data in the same source swaps only the `<tbody>`, so the frame stays, and a
  scroll under way goes on. The `<tbody>` holds the number of rows, which `tables.js` writes in the
  table's `aria-rowcount`. Each row that takes the focus has an id, of its position: htmx gives the
  focus back to the row at that position. A frame that is drawn again, such as when its page shows
  again, goes back to where the user scrolled. `tables.js` keeps the scroll position of each frame,
  in `sessionStorage` while the page loads again, for one value of the frame's
  `data-virtual-scroll`. The server changes this value with the sort, the search, the filters or
  the source. The `<tbody>` holds it too (`data-asked`). It differs from the frame's when another
  tab sorted the table: the page then asks for the frame again.
- **A table's parts.** A sort, a search, or a filter swaps only what it changes (the headers'
  row, the `<tbody>`, the count, the filter bar), never the search field being typed in. The
  `<tr>` and `<tbody>` go each in an `<hx-partial>` of its own: bare, they switch htmx's parsing
  of the whole answer to a table's rules, which mangles the fragments after them. An invalid
  filter value swaps only its message, which `syncInvalidFields` marks the field by.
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
(`RenderTarget.renderers`). A session never gives one id to two views: a page left open in another
tab of the same session, or a post that arrives late (a hole in [`PostOrder`](web-sessions.md)),
names a view that is gone, and gets 404. It never acts on the view that came after it. Ids made from
`id()` broke this: Python gives a freed view's address to a new object, so the next record of a list
took the id of a record deleted.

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
  page's or a tab's own view at its first build (`_BuiltWhenShown.build`, see
  [Pages, tabs, and dialogs](web-pages-and-header.md#pages-tabs-and-dialogs)). It holds a map of
  `id(view)` to the view, its number and its path, on the session's lock, and drops it at the pass's
  end. The map holds its views, so no other object takes the `id()` of one while the pass runs. A
  pass inside another, such as a tab built by its page's build, keeps the outer map.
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
  (`WEB_KEY`), set past attrs, so a view's class needs a `__dict__`, as `define_view` makes it. The
  renderers that a [page freed](web-pages-and-header.md#pages-freed-and-built-again) makes again
  then take back the same ids. The parts of a form row in a list share one number from then on. Only
  the views that the page freed take back their number (`RenderTarget.claiming`): a copy of a view
  has its number too, and gets another one. The session keeps a bit per number freed, so that no
  view that the app makes meanwhile takes it, and so that a post that names it is told from one that
  names nothing.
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
- **Links that read a view's file.** A table's CSV, a console's text and a chart's image are plain
  links, or a form's GET for a pie's image: no header names the page's session. Their address names
  it (`RenderTarget.resource_url`, `session=<page_tag>`, see
  [Sessions on the web](web-sessions.md)), and their routes refuse a request without it or with
  another one with 404, never a redirect, which would save the page as the file. After a wake, the
  counter starts again: an old page's link could name another view. An image's and a mesh's
  addresses name their content's digest (`version`) instead: a session serves them only at that
  digest, so they need no tag, and the browser keeps them over a wake. The text of a large table's
  copied rows, which `tables.js` fetches, names the session as the links do.
- **Uploads.** A field's upload is kept in `uploads/<widget id>/`, which a wake keeps: a field's
  id then names the same folder again. A table's cell uploads, in `uploads/<table id>/`, are
  removed when no cell holds them, but only those that this session made: after a `--reload`
  whose code moved the fields, another table can have the id of the folder.

## Testing the web backend

Tests drive the examples over HTTP with Starlette's `TestClient`, in `tests/webcore/`: a module
per family of `_renderers/` or per other module of `webcore`. The clients ask for `127.0.0.1`
(`LOCAL_SERVER` in `tests/webcore/support.py`): the server refuses the client's own name,
`testserver`. `tests/conftest.py` removes `COMPOSEUI_ALLOWED_HOSTS`, which a shell may set.
The behavior that only a browser
shows (the caret, shortcuts, the `aria-invalid` sync, the offline page, history, opening
dialogs) is in `tests/test_browser.py` (`make browser-test`).

## More about the web backend

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- <a id="order-and-sessions" name="order-and-sessions"></a>
  [Sessions on the web](web-sessions.md)
  - <a id="reloaded-pages" name="reloaded-pages"></a>
    [Reloaded pages](web-sessions.md#reloaded-pages)
  - <a id="cookies-and-the-browser" name="cookies-and-the-browser"></a>
    [Cookies and the browser](web-sessions.md#cookies-and-the-browser)
  - <a id="the-user-and-log-out" name="the-user-and-log-out"></a>
    [The user and Log out](web-sessions.md#the-user-and-log-out)
  - <a id="sessions-on-disk" name="sessions-on-disk"></a>
    [Sessions on disk](web-sessions.md#sessions-on-disk)
- <a id="the-page-s-scripts" name="the-page-s-scripts"></a>
  <a id="the-pages-scripts" name="the-pages-scripts"></a>
  [The page's scripts](web-scripts.md)
- <a id="the-mesh-view" name="the-mesh-view"></a>
  [The mesh view on the web](web-mesh-view.md)
- [Pages, dialogs, and the header on the web](web-pages-and-header.md)
  - <a id="pages-tabs-and-dialogs" name="pages-tabs-and-dialogs"></a>
    [Pages, tabs, and dialogs](web-pages-and-header.md#pages-tabs-and-dialogs)
  - <a id="pages-freed-and-built-again" name="pages-freed-and-built-again"></a>
    [Pages freed and built again](web-pages-and-header.md#pages-freed-and-built-again)
  - <a id="the-header-icons-and-images" name="the-header-icons-and-images"></a>
    [The header, icons, and images](web-pages-and-header.md#the-header-icons-and-images)
