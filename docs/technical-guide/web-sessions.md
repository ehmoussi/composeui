# Sessions on the web

These sections cover the order of a page's posts and of its answers, the sessions,
reloaded pages, cookies, the user
and Log out, and the sessions on disk.

The server handles the posts of a page in order, in the session that its cookie or its
address names.

- **Order.** The server handles a page's posts in the order that the page sends them (`order.py`).
  Without it, a field's value, posted as a click on a button blurs the field, can reach the server
  after the click. In `htmx:before:request`, `page.js` sets the page's id on each request, and a
  number on each post. The routes await its turn on the event loop, no thread held, for at most
  `ORDER_TIMEOUT` (2 s) for a post that never comes. The posts that came after the missing one wait
  for it together: when their waits end, they still start in their order, so a text goes before the
  click that followed it. While a callback is slow, the posts that wait behind it start one by one,
  `ORDER_TIMEOUT` apart. A change wakes only the lowest post that waits: to wake them all costs the
  square of their number. No post replaces one under way (`hx-sync` with `replace`): the page would
  drop the answer of a post that the server handled, with every change that it holds. Each click
  leaves at once, also while an earlier one from the same button waits for its answer (see
  [Requests and updates](web-backend.md#requests-and-updates)). A large table sends each place that
  the user scrolls to from a copy of its field. The copy stays in the page until its answer shows,
  also when another answer replaces the field, and tells which places are posted already. A session
  keeps the order of `MAX_PAGES` (32) pages. For each page, it keeps up to 64 numbers that later
  posts overtook, however far below the highest number they are. The post of a large upload takes
  its turn once received: the user may have typed hundreds of keys since, a post each. The end of an
  edit that got no answer comes again under a new number, and names the first one's as `lost`:
  `PostOrder.take_over` tells whether that one came (see "An end of edit without an answer" in
  [Listeners, tables, and types](web-scripts.md#listeners-tables-and-types)). Save's form
  (`cui-save`), submitted without htmx, carries no header: `page.js` sets its hidden `page` and
  `post` fields as it is submitted. The text typed since a field's last post goes before any other
  numbered post (see "A text field left" in
  [Listeners, tables, and types](web-scripts.md#listeners-tables-and-types)). Holding the posts back
  in `page.js` fails instead: htmx drops a held request whose element a swap has since replaced, and
  gives no promise to wait on for a trigger's request.
- **The order of the answers.** An answer can reach the page after a later one. Shown as they come,
  the earlier one would put older rows over newer ones, or the lines of a console in another order.
  So each htmx request carries the page's id, and the session numbers its answers to each page as
  it makes them, under its lock (`ANSWER_HEADER`, `AnswerOrder`). `page.js` shows them in this
  order. The page can't number its requests instead: a poll that leaves while a large file goes up
  is answered before the file. A session keeps the numbers of `MAX_ANSWERED_PAGES` (256) pages: the
  answers to one forgotten start again at 1, and the page, which sees it, follows. The first one
  brings every widget that the page shows, as the session no longer knows what the page lost.
- **An answer that comes too early.** Such an answer waits for the earlier ones, and htmx takes its
  request as still under way: a text field's next post waits too (`ANSWER_SHOWN`). It waits only
  while a request under way may bring a missing number, and for `ANSWER_WAIT_MS` (5 s) at most. The
  page counts this time again from each part that it receives of an earlier answer.
- **An answer that is lost, or that comes after the wait.** The network can fail after the server
  handled a click: its answer never comes. The page sees the missing number at the next answer. It
  goes on without the missing one, and drops it if it comes later. Once the page showed an answer,
  each htmx request gives the number up to which it waits for none (`SHOWN_HEADER`), and those up to
  it that it lost, if any (`LOST_HEADER`). Until the page reports an answer, `AnswerOrder` keeps the
  ids of the widgets that it brought, not their HTML. It keeps the last `_MAX_SENT` (256) answers of
  a page that reports none, and forgets the older ones. The next answer brings these widgets again,
  as they now are (`WebSession._take_lost`). It also brings the language, the title and the jobs'
  poller, which any answer may have held, and the page's address if a lost answer gave the last one.
  The session keeps the ids for that answer too, in case it is lost. The page doesn't load again: a
  text being typed stays.
- **The parts of a widget.** A table's search field must not change while the user types in it. So a
  widget that can swap a part alone, such as a table's rows, names the fields that mark its parts
  (`_part_marks`). The session keeps these marks with the id, and sends the same parts again. The
  other widgets come whole: a console or a `ListView` sends only what is new, which would follow
  lines or items that the page lacks. The page puts the text that the user types in one of its text
  fields back in the new field ("A text field swapped in" in [The page's scripts](web-scripts.md)).
- **The dialogs.** A dialog is at the end of the page, apart from the widget that holds it. If its
  record is gone since the lost answer, the next answer deletes it: nothing else would. If the page
  never got it, `page.js` adds it in `htmx:before:swap`.
- **When the page asks.** Once it goes on without an answer, the page polls the jobs' route at once.
  After a request that got no answer, or an error of the server or of a proxy (5xx), it can't tell
  whether the server handled the request: only the number of a later answer tells, or the poll that
  names a failed post (see below). So it polls `POLL_RETRY_MS` (2 s) later, unless its poller asks
  sooner, and again until an answer comes. A post waits up to 2 s for the one before it
  (`ORDER_TIMEOUT`), so the server can take it after that poll. The page then polls once more
  (`SERVED_LATE_MS`). The change of a click then appears without another click. A poller that only
  follows other sessions keeps its address, so that its asks don't keep the session alive.
- **A post that never came.** The browser can change what it shows before the answer: a dialog's
  button closes it, a click checks a box. If the post never reaches the server, the page and the
  server differ. For the server, the dialog is still open. So the app's code that opens it again
  changes nothing, and nothing goes to the page. `page.js` keeps the number of each post that got no
  answer, or an error of a proxy (above 500), in `unsurePosts`. It keeps the id of the post's widget
  too, unless the widget is a dialog still open, or holds one, such as a list of files: to swap it
  would take the focus, and a name typed there. The next poll names them (`FAILED_HEADER`), 64 at
  most. `PostOrder.refuse_missed` finds those that never came. The answer names these
  (`MISSED_HEADER`) and brings their widgets as they are: the dialog opens again. From then on, the
  server refuses these posts, and the later ones don't wait for them. The server gives the same
  answer if the page asks again, as that answer can be lost too. The changes of a post that came
  show as for any lost answer (see above). For a page that the order forgot (`MAX_PAGES`), a post
  that came can be named as one that never came: the message asks the user to check first.
- **A choice made during the poll.** The user can change a widget, such as a drop-down list, just
  before a poll that names failed posts, or while it is under way. The poll's answer can hold the
  widget from before that change. So the page drops from that answer each part that holds the widget
  (`askingPolls`), and names the answer as lost: the next one brings the part as it now is.
- **No click goes again by itself.** After a long cut, a deletion would run without the user, on
  data that may have changed. So the user answers the dialog again. A typed text does go again,
  before the next post, under its own rule (`PostOrder.take_over`, see "An end of edit without an
  answer" in [Listeners, tables, and types](web-scripts.md#listeners-tables-and-types)):
  `unsurePosts` leaves it out. A dialog that opens again keeps the text typed in its form, which the
  server doesn't have yet.
- **What the page says without an answer.** One second after a post fails, a toast says that the
  server doesn't answer (`connection_notice`). It goes at the next answer. If the server says that a
  post never came, the toast says so. It stays until the server answers a post sent later, or the
  user closes it. The toast is in the dialog on top, if any: the rest of the page is inert. The
  delay hides the requests that fail as the user leaves the page. A post without an answer that the
  browser doesn't report as failed shows no toast: the page can't tell a silent network from a slow
  callback.
- **What a page that nobody acts on says.** `page.js` counts the polls in a row that got no answer,
  or a proxy's error. A stream that ends makes the page poll at once, so they count there too. After
  `MAX_FAILED_ASKS` (5), the same toast says that the page may be out of date. So does a poll that
  gets nothing for `SILENT_ASK_MS` (30 s), as a silent network fails no request for minutes: a slow
  callback looks the same, and the text is true then too. Any other answer starts the count again.
  A toast about a post says more, as an action can be lost: it stays, and a post that fails later
  replaces this one. Once the user closes either toast, this one waits for the next cut
  (`isCutKnown`).
- **An answer of the app, or of a proxy.** A status above 500 is a proxy's, and 500 is an error of
  the app. A 404 can be either: Traefik answers it once the app's container stopped. So the app
  marks its own (`NOT_FOUND_HEADER`), and `isUnanswered` takes one without the mark for a server
  that doesn't answer, for a click as for a poll. A proxy that replaces the app's error pages
  removes the mark (see
  [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)).
  A 401 or a 403 never counts: a login proxy sends them, and the server can be well.
- **A small change shows at once.** A click must not wait for the thousands of rows of the click
  before it. So the page also shows an answer of at most `EARLY_LENGTH` (20,000 characters) as it
  comes, then again in its turn, over the earlier ones. It does so only when each part replaces a
  whole widget that the page shows, such as a text or a button: shown twice, such a part looks as if
  shown once. Lines added to a console would show twice, so their answer waits. So does an answer
  that holds a dialog, a new address for the page, or a field, which the user can edit between the
  two swaps. A map without one of its parts, such as its points' places, waits too (see
  [Maps, the text editor, and notifications](web-scripts.md#maps-the-text-editor-and-notifications)).
- **Sessions.** A signed cookie maps to a `WebSession`, which holds its renderers by id and an
  `RLock` (the timers of the status bar and of the notification take it through
  `call_on_main_thread`). A request whose session is gone answers `HX-Refresh`. The tabs of a
  browser share one cookie. So a tab left open on a page of an ended session sends the cookie of a
  newer tab's session. The session ended when the server restarted, or when it expired. The newer
  session doesn't have the views of the page. Worse, it gives the views in fields the ids that the
  page shows (see [Widget ids](web-backend.md#widget-ids)). So each page names its session's
  `page_tag`. `page.js` sends it with each htmx request (`X-ComposeUI-Session`), and Save's form in
  its `session` field. `_session` in `routes.py` answers a request with another tag as if its
  session were gone. A plain link, such as a download, sends no header: the links that read a view's
  file name the tag in their address instead (see [Widget ids](web-backend.md#widget-ids)). Save's
  form of a page of another tag gets a page that says the study wasn't saved (`notice_response`),
  not the app's page, which would look saved. It says that the changes are lost only when the cookie
  names no session. A session woken from the disk makes a new tag, so its old page's Save gets "This
  page is out of date", and its work is kept. Pressing Save takes the focus from a changed field,
  whose post can answer `HX-Refresh` before the form leaves. So while Save is pressed, or its form
  is sent, `page.js` ignores a reload that says the page is out of date (`STALE_HEADER`, in
  `htmx:before:response`): Save then gets the server's answer. Such a reload comes back with the
  page's next request. A Save that downloads its file leaves the page in place, and no event of the
  browser says that its answer came. So the answer sets a cookie, `cui-saved-` and the page's id,
  that holds Save's post number (`SAVED_COOKIE`). `page.js` looks for it at each answer, and every
  200 ms until it came. Then it reloads at the next reload marked out of date, such as a `--reload`
  server's after a restart, and asks for what Save's action changed. Another press or a key ends the
  wait for the reload too.
- **A session that ends while a request waits.** A request finds its session, then waits for the
  session's lock. Meanwhile, Exit in another tab can close the session. So each of these requests
  checks that the session goes on once it holds the lock, before it runs the app's code or reads the
  model (`WebSession._check_not_ended`). Exit's event lets the lock go before its answer drops the
  session, so the event marks the session first (`is_leaving`), and the check refuses both. The
  requests are a view's event (a click, for example), Open, Save, a file, Log out, a fragment, a
  jobs poll, a page's load, and the study's link. `SessionEndedError` stops the request, which gets
  the answer of a request without a session:
  - By default, the page reloads (`ended_session` in `routes.py`). A session saved to the disk
    meanwhile wakes then.
  - The page whose Exit it was goes where Exit sent it, for an event, Open, a file, a poll or a
    fragment: a reload would stop it on its way (see "A page that ended its own session" below).
  - Save's form gets the page that says the study wasn't saved, and Log out goes to the logout
    address.
  - A page's load goes to the same address again, which starts a new session. So does the study's
    link, which then goes to the app's page (`_loaded_again`).
  - The poll of another page that only follows other sessions stops.
  - Save's form sent by the page whose Exit it was sends that page on where it went too.

  A table's CSV link makes the same test itself, and finds no table. `WebSession.save` runs Save's
  action, writes the study and emits `saved` under one hold of the lock, so another request can't
  end the session between them.
- **A session that a job closes.** A job's callback can call `MainView.close` between two requests.
  The next answer, such as the jobs poll's, sends the page to a new session and drops the closed one
  (`Answer.leaves_to`). A page that loads first starts a new session too
  (`WebSession._check_not_closed`), or goes to the logout address if the callback also logged the
  user out.
- **Expired sessions.** The request that finds a session expired is often another user's. It holds
  the store's lock, sometimes on the event loop. So the store only takes the session out, and a
  thread closes it (`SessionStore._end_apart`): the session's own lock and the model's `close` keep
  no user waiting, and an error of `close` goes to the server's log. The page's load that names the
  expired session waits for that end before it builds a new one, whose model may need what the old
  one holds. The server waits too as it stops (`wait_for_ends`).

## Reloaded pages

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
- **A page that ended its own session.** After Exit, or Log out in an app that closes too, the page
  stays until the next one comes. The user can still act on it, and it can still poll. The answer
  must not be a reload: the browser would drop the navigation under way, even the one to the logout
  address, and the user would stay logged in. The next page would also say that the session ended.
  So `SessionStore.drop` notes the page that left and where it went (`WebSession.departure`), before
  it closes the session.

  The network can also lose the answer that sends the page away. The server can't tell a page that
  lost that answer from a page on its way to a slow one. So it sends both to the noted address, in
  an answer that it marks (`_leave_again`, `LEFT_HEADER`). The page that lost the first answer
  follows the marked one, without a click: after a request that failed, a page asks again 2 s later
  at most. A page on its way ignores the marked answer, which would ask for the next page again.

  No event says that the user stopped the next page, or that it was a download. So after 10 s, the
  page follows the marked answer to the user's next action, but not to its own requests, such as a
  poll. When a request sent after these 10 s fails, the page follows the next marked answer, as the
  first time. The answer to a click on Log out has no mark: when the session goes on after it, a
  second click leaves at once.

  The store keeps the address for `session_ttl`, a minute at least, and gives it to the session's
  user alone: another user can log in with the same browser, and the logout address would log that
  user out. Past 10 000 pages, it forgets the oldest ones that left more than a minute ago. Once it
  forgot the page, or the server restarted, the page's next request reloads it: after a Log out
  whose answer was lost, the user stays logged in.

  Save is a form's post, which itself stops the navigation under way: its answer sends the page on
  where it went (`_goes_on`).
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

## Cookies and the browser

The cookies hold what must be known before the session's main view is built.

- **The browser's id** (`MainView.browser_id`). The session cookie holds it beside the session
  id, under `BROWSER_KEY`. It lasts `browser_ttl`, or `session_ttl` if longer: a session ends
  with its cookie. It lasts at most `MAX_COOKIE_AGE` (400 days), the most that a browser keeps a
  cookie, which also takes an endless `session_ttl`. One cookie rather than two: two cookies
  could part, one cleared or expired while the other stays. The id is a random value of its own,
  so that showing it gives no session. `routes.py` gives it to the main views that a request
  builds or wakes (`building_for_browser`). It makes the id as it builds one, or just before,
  with the page that asks for the time zone (`_before_session`). A request that does neither,
  such as a poll, changes nothing in the cookie: its answer can only renew it (see below). New and
  the check of a study build their initial view for the same id (`MainView._initial_view`): an app
  that reads it as its view is built would read the server's account instead.
- **When an answer sets the session cookie** (`_SessionMiddleware`). The tabs of a browser share the
  cookie, and an answer can come late, such as that of a long upload. If each answer gave the cookie
  back as its request sent it, a late one would name the session that Exit in another tab ended. The
  browser would then lose the session that it started since. So an answer sets the cookie only when
  its request changed what the cookie holds, or to renew it. It renews a cookie older than a minute,
  or than a hundredth of its life if that is shorter, so that a page used for long without a reload
  keeps its session. It doesn't renew the cookie of a session that ended, nor one that another
  answer replaced, such as for another user: the server remembers what the last 10,000 replaced
  cookies held. An answer that a cache may keep, such as a static file, never renews it either. One
  order remains: an answer sent before Exit that reaches the browser after the next page's.
  ComposeUI does this itself: Starlette before 1.0 sets the cookie with each answer, and later
  versions only once it changed.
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
- **A session per tab** (`WebSettings.session_per_tab`, `SessionStore.per_tab`). The cookie keeps
  only the browser's id, and the tab's address names its session (`TAB_QUERY`, `?tab=`). The address
  goes with each request that a reload, Back or Forward makes, which the page's script can't give a
  header. `_session_id` in `routes.py` reads the id: from the page's `X-ComposeUI-Tab` header
  (`TAB_HEADER`, which `page.js` sends with htmx's requests and `ComposeUI.fetch`), from Save's form
  field, or from the address of a request without headers. The renderers write that address with
  `RenderTarget.url`: an image's, a link's (a table's CSV, a console's text, a chart's image, a
  download's ticket), the text of copied rows, and a hidden field in a form that gets its fields (a
  pie's image). `charts.js` keeps the field as it writes a chart's image address. A page's load
  without the id, or with an id that names no session of this browser, gets a new session and a 303
  to its address. A load at that address without the cookie, by a client that asks for no HTML,
  comes from one that keeps no cookie: a new session would get another 303, without end.
  `_without_cookies` answers it that the app needs cookies, and drops the session that the 303 named
  (`SessionStore.drop_unclaimed`), which no request with its browser's cookie reached yet
  (`_Entry.claimed`). A copy of a used tab's address in a new browser still gets its own session. An
  address that no route can be (`ROUTE_PATH_PATTERN`), such as `/favicon.ico`, gets a 404 before any
  session is built: the browser asks for its icon at each page's load. Another address of no page
  drops the session that it made, which no page holds. The id alone opens nothing: each store entry
  keeps its browser (`_Entry.browser`, saved beside the session as `BROWSER_NAME`), and `_entry`
  compares it as it compares the user. A request that builds no session, such as a poll, makes no
  browser's id (`_owner`), so it sets no cookie. A copy of a tab's address in another tab of the
  browser would share the session: as its page loads, `page.js` asks the other tabs on a
  `BroadcastChannel`, and moves to the page's address without the id if one shows the session. The
  session served the copy's load first: the page of its address opened, the fragments kept for the
  next answer went with the page, and so could a log out that the app asked for. So the tab that
  answers reloads, unless a Save may still answer, and the copy starts no download (`askingTabs`)
  until no tab answered in `TAB_ANSWER_MS`: the files are the other tab's. A reload asks nobody, as
  the page it replaces is gone. Web Locks would need no answer from the other tab, but the page that
  a reload replaces can still hold its lock as the new page asks: a reload would then lose its
  session. A tab that doesn't answer leaves two tabs sharing a session, as without the option.

## The user and Log out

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
  change the session. `log_out` only sets `WebMainRenderer.is_logging_out`. A job's callback runs on
  the job's thread as it ends, under the session's lock, so it can set the flag between two
  requests. Each answer that sends the session's pending changes checks it
  (`WebSession.take_log_out`): a post and a fragment send the page to the address with
  `HX-Redirect`, a jobs poll too, and a page's load with a 303. So does Open's answer, whether the
  study opened or not. Save's answer is a file: the page's request after it, a jobs poll, checks it.
  The check clears the flag: a session that stays doesn't send its next page away again. After
  `close`, the page goes there too, and the session is dropped as on Exit. The address is the app's
  own setting, never the request's, and `WebSettings` refuses one that isn't a path or an `http` or
  `https` URL in ASCII: it goes in a header. A path that starts with `/\` is refused too: a browser
  reads it as `//`, another site. The answer takes the flag under the lock that ran its request, so
  another tab's answer can't take it first (`Answer.leaves_to`). If that answer is lost and the
  session goes on, the page's next request gets the address again, and a second Log out runs no
  `on_log_out`. A later log out, such as another tab's, ends this (`AnswerOrder.forget_departures`):
  the user can have logged in again since. Without the session, the route sends the page to the
  address at once. While a job that `on_log_out` started runs, and while the flag is set, the route
  runs no `on_log_out` (`WebSession.log_out_clicked`). The flag outlives the job: the job leaves the
  running set as its callback sets the flag, before a request takes it. A second job's `log_out`
  would set the flag in a session that stays, and send the user back to the proxy at their next
  visit. `specs/LogOut.tla` models the flag and these answers.

## Sessions on disk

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
  3. **Restore.** `get_or_create` decides under the store's lock whether to find, restore, or create
     a session. If there is no room to restore a session, the store refuses the request. It does not
     create a replacement that would take over the old session's cookie. The store rebuilds the
     session outside its lock, and `open_saved` loads the saved state. The session gets a new
     `page_tag`: the counter's ids of the views not in fields start again (see
     [Widget ids](web-backend.md#widget-ids)). When a widget POST sends the old tag, its route
     responds with `HX-Refresh`, and htmx reloads the current page. The old page's link to a CSV
     export, a console's text or a chart image names the old tag, and gets 404. Reload the page to
     get the new link.

  **Lock order.** The sweep calls `WebSession.can_hibernate` with the session's lock held.
  It releases that lock before it takes the store's lock. No code holds the store's lock while
  it waits for a session's: every user's request takes the store's (see "Expired sessions"
  above).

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
    `keep_all` releases it once the job threads of the closed sessions have ended, also of those
    closed before the stop, such as by Exit (`SessionStore._note_working`): their uploads, in the
    folder, go only then, and the next server's start would take them for a crash's. On Windows, the
    release unlocks first: Windows releases the lock of a closed file only after a delay.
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
    `uploads/composeui-*` in the folder, not to the system's temporary folder, which a new container
    or a reboot empties. `_saved_uploads` owns only a directory there, so a save that names another
    one, such as another server's in the temporary folder, never deletes it. A session that wakes
    holds again the upload of each field that its saved path or files name in that directory
    (`_hold_saved_uploads`), under the field's new widget id, so the field's next upload removes it.
    A field on a page not built yet holds it under the id that its field's number gives it when the
    page is built ([`FieldIds`](web-backend.md#widget-ids)). The upload's folder must be one made
    for that kind of field (its widget id's last part), and no other field may name it: a path that
    the user copied from another field, or from a table's cell, would else be removed with the
    field's next upload. An upload view whose saved files are elsewhere, or gone, holds none. At
    start, the store removes the directories that no save names: those of the sessions in memory
    that a crash lost. A file arrives in the temporary folder first, and is moved there once whole.
    The store makes the folder's path absolute, so the uploads' paths are too: before Python 3.12,
    `mkdtemp` gives a relative path in a relative folder.
