# File transfers on the web

This page explains how the web backend receives uploads and sends downloads. It also covers how
the Open and Save actions transfer a [study](../user-guide/core-concepts.md#studies) file. For
request order and session lifetime, see [Sessions on the web](web-sessions.md).

## Uploads and Open

- **Uploads.** `widget_file` reads the multipart body itself (`uploads.py`), not through Starlette's
  form parser, whose spooled file a route can only copy. The body goes to a scratch file with no
  lock held, and `WebSession.pick_file` moves that file. A file over the limit keeps being read, to
  answer in a notification, but stops going to the disk. Open reads its study in the same way, for
  the limits on a part's headers: Starlette's parser has none on Python 3.9, where 6 MiB of headers
  kept the event loop busy for 8 seconds. A replaced upload stays until `jobs.is_running` is false:
  nothing says which file a job reads, and a job may not have opened it yet. Holding a file through
  the app's code would bring the same failure back each time an app forgets. Before it removes one,
  the session reads the paths that its views show (`_shown_folders`): an upload view's files, a path
  field's path and a table's path cells. An upload that one of them shows, such as a path that the
  app copied, stays until the session ends. A table cell's upload goes through the same check at the
  table's next upload. A path field counts with the path typed, outside `server_roots` too, and the
  paths compare once resolved. The walk runs only when an upload is to be removed. A cell of any
  column can be a path cell, as `cell_widget` decides, so the walk tests the text of each cell for
  the names of the folders to remove, which `mkdtemp` makes unique, with one pattern in one pass
  without a Python loop: about 100 ms for a million rows of two columns, for any number of folders,
  such as those that a long job holds. Only a table whose text has a name is read again, for the
  widget and the path of each such cell. A path that names the folder through a link, or a relative
  path without the folder's name, is not seen. Nor is a text that names no file, such as one with a
  null byte, or a loop of links. A source's table has no path cells, so a large source is never
  read.
  The session keeps a weak reference to the upload view of each upload (`_HeldUpload`), not its
  renderer: a view on a page not built yet has none, and its `clear()` lets the upload go too, as
  does the end of a field's view that the app replaced on such a page (the garbage collector's,
  for a view in a cycle), unless another view shows its files. On a page built, the app can't
  replace the view: the assignment raises `MissingRefreshAttributeFunctionError`. A list's record
  that the list removed keeps its upload until the session ends, which the app may still read.
- **No limit for one user.** `upload_limit` gives the limit of each layer: the body's
  middleware, the route, and the page's `data-max-upload`. It is None on a server of one user
  (`--local`, or a client whose `multi_user` is False), as Qt and Textual read files of any
  size. `study_limit` does the same for Open, with the page's `data-max-study`. `WebApplication`
  reads `--local` in its `__init__`, before it builds the template main
  view, which reads the client, and leaves it in the command line: a `--reload` server's next
  process builds the app again from that command line. `WebApplication` refuses such a client
  with a `user_header` or allowed host names as it is built, so also when an app serves its
  `create_starlette_app` without `run`, and `run` refuses a `--host` that isn't a loopback
  address. A proxy that sends neither can't be detected.
- **Several files at once.** The receiver writes each file part to its own scratch file. It
  keeps what a chunk brings by part, because one chunk can end a file and start the next one.
  `max_upload_size` counts the bytes of all the parts. `WebSession.pick_files` gives several
  files only to a `FileUploadView` with `multiple`; any other widget refuses them (400), as
  its page never sends them. A `multiple` view gets one file this way too, so its names do not
  depend on how many files came. The files keep their own names when every system can hold them
  (`_own_name`), because a file can name another one. Two names that one folder cannot hold
  apart (case, or composed and decomposed accents) refuse the choice. The files go to a new
  folder, which the field holds only once all of them are there. A move that fails removes
  that folder, and the field keeps its previous files.
- **Files dropped on an area.** A drop adds no route. `page.js` puts the files dropped on a
  `drop_area`, or those of a folder, in the view's hidden file input, then fires its `change`:
  htmx sends them as it sends a choice, with the same checks of size and count, the same
  order, and the same "Uploading..." mark. The server gets the same post as for a click, so a
  crafted drop can do nothing that a crafted choice cannot. The page reads a folder with
  `webkitGetAsEntry`, a part at a time (`readEntries`), and skips its hidden names and the
  types that the input doesn't accept. It stops at the first limit passed: the entries read
  (`MAX_DROP_ENTRIES`, which Qt and Textual share through `dropped_files`), the files kept
  (`MAX_UPLOAD_FILES`), or their size (`max_upload_size`). The time to read a folder grows
  with its entries, not their size, and the page knows a file's size without reading it. It
  sends the base names only, as a choice does: keeping the folders would need a check of each
  part of the path on the server. A drop that the page refuses names the refusal to the
  route, as a choice too large does: `one_file` for several files on a view without
  `multiple`, `no_file` for a folder without a file of its types, and `large_folder`,
  `folder_too_many` or `folder_too_large` for a folder whose reading stopped, named alone, as
  the page doesn't know how many files it holds. The area takes no
  drop while its files go or while it reads a folder; a folder read after the area was swapped
  goes to the area with its id, if it still takes a drop.
- **An upload in the app's folder.** With `upload_folder`, `_keep_in_folder` takes the name
  first with an empty file opened exclusively, so two sessions never share it. A name that a
  table's cell holds counts as taken, even with its file gone: the same text would reach the
  cell, and no edit would say that the file changed. The file is written beside the name, then
  replaces it. The session never tracks the file. It deletes it only when no cell holds its
  path at the end of the edit, since the app would never learn of it. A path with
  `server_roots` refuses any upload, because its page sends none and a crafted one would write
  in that folder.
- **A long upload and the order.** A file's post takes its turn (`order.py`) once its whole body
  has arrived, so a later post runs first after `ORDER_TIMEOUT`. Waiting for the upload would
  hold every click for as long as the network takes. So `page.js` marks only the upload's own
  button, and the docs say that a click does not wait.
- **Open** applies an upload to a scratch instance first (core's `load_state_data`), so a bad
  file never half-loads. Responses send `Cache-Control: no-store` and controls set
  `autocomplete="off"`, so a reload always shows the server's state.
- **Open over unsaved changes or a calculation.** The browser's picker sends the file at once, so
  the question comes after the upload: `WebSession.load_state` moves the file to a scratch folder of
  its own (at most `max_study_size`) until the answer, a post of its own. The file belongs to the
  dialog's pending call. The dialog doesn't tell when a question is canceled or replaced, but it
  lets go of the call, and a finalizer (`weakref.finalize`) then removes the file. An app that
  overrides `ask_discard_changes` and keeps the call keeps the file for as long. The end of the
  opening and the end of the session remove the file at once. A second upload replaces the first
  one, unless it is refused: the question then stays, with its file. A session that asks doesn't
  hibernate (an open dialog), so the file never needs saving. A file of another type, or too large,
  is refused before the question. `page.js` keeps a study over the limit (`data-max-study`) and
  posts its name alone, as `too_large`: the server would answer 413 to its body, which shows
  nothing. Open leaves `min_free_disk` free, also once the archive is unpacked, only when the app
  raised `max_study_size` (`study_free_disk`). A small study opens on a small disk too, and a server
  of one user fills the user's own disk.
- **The dialog of a long Open or Save.** The server's answer comes once the work is over, so
  `page.js` shows the dialog itself, 0.3 s after the post: a copy of a hidden one that the page
  holds in the user's language (`file_progress`). An Open's Cancel stops the request while the file
  leaves. The page then names the post to the server, as one without an answer, so that the later
  posts don't wait for it. A post that answers a question about the study (`data-guards-study`),
  such as Discard, can open it, and shows the dialog too. The browser doesn't tell a script that it
  stopped a form's post: the user can close a Save's dialog, which would else stay for good. The
  posts sent meanwhile still wait for Save's.
- **A change sent before a study opened.** Another tab, or a click just before the dialog, can post
  a change that waits for the session's lock while a study opens. The routes of an event, of a file
  and of Save read `WebSession.studies_opened` as the post comes. Once it has the lock, the session
  refuses the post if another study opened since: it sends the widget as it now is, and a
  notification. Save then downloads nothing.
- **The action's own `triggered`.** Open and Save fire it first, as the other backends do.
  Their post names the action (`trigger`), which must be an Open or a Save action that the
  page lets act. Otherwise, Open answers 400 and loads nothing. Save answers 204 without the
  file, and a notification says that the study wasn't saved. The next answer draws the
  action as it now is. Open's answer carries what the action and the study changed, such as
  the page shown and its address, as any event's answer does: the page doesn't reload when the
  study opens.
- **Save and download a study.** The Save form sends `POST /_composeui/state/download` without htmx.
  `WebSession.save` fires the action, writes the study and marks it as saved, then emits the main
  view's `saved`. The response contains the study file, also when a callback of `saved` raises: the
  session logs the error. `GET /_composeui/state` downloads the study without marking it as saved,
  and without `saved`. A link can request the file without an explicit Save action, and the user may
  never get the file.
- **A study that Open would refuse.** `WebSession._too_large_to_open` compares the study that Save
  wrote with Open's limits (`study_limit`): the size of its file, and that of its archive once
  unpacked. Over one of them, the file still goes out, because the user may have no other copy.
  But the study isn't marked as saved, `saved` isn't emitted, and a warning says why. So New, Open
  and Exit still ask. `GET /_composeui/state` doesn't warn, as it saves nothing.
- **A study that can't be saved.** A field can hold a value that JSON can't, or that Open would
  refuse. Save then answers 204 without the file, and a notification says that an internal error
  occurred. The link's GET answers 409 with a page that says the same. Only the server's log names
  the field.
- **A job that holds the database.** While a job waits for the page in a transaction
  ([`EndlessWaitError`](web-backend.md)), the study can't be copied. Save answers 204 without the
  file, and a notification asks the user to try again. The link's GET answers 409 with a page that
  says the same.
- **What Save's action and `saved` changed.** The file can't carry it. `WebSession.trigger_save` and
  `WebSession._emit_saved` keep the changed views in `pending`, as a job's callback does. The next
  answer sends them, the new address, and the language, the titles and the jobs' poller if they
  changed. See "What the page shows" in [Requests and updates](web-backend.md#requests-and-updates).
  `page.js` asks for them (`GET /_composeui/jobs`) once Save's answer came, which the `cui-saved-`
  cookie tells. When this request fails, such as to a server that stopped, the changes come with the
  next answer.

## Downloads on the web

Unlike the Save form, `DownloadView` sends its POST through htmx, which reads the response
for page updates. The POST does not return the file. Instead, the session gives the browser
a link with a ticket. The browser follows the link to receive the file.

### Download steps

The diagram shows the default path, where `content` runs during the POST.

![The POST returns a ticket link. A separate GET returns the file.](../images/web-download.svg)

1. A click on a `DownloadView` sends an htmx POST. `prepare`, if set, runs first, during the
   POST. By default, `content` runs during the POST too. With `in_job`, the POST starts a job
   that runs `content`. In both cases, `MainView.download` passes the result to
   `WebMainRenderer.download`. The app can also call `MainView.download` directly.
2. The session keeps the file under a ticket: 128 random bits (`webcore/downloads.py`).
3. Event responses, the jobs poll, and the full page list tickets not yet fetched.
   `downloads_marker` adds a link per ticket in `#cui-downloads`.
4. `page.js` follows each ticket's link once (`startDownloads`):
   `GET /_composeui/download/{ticket}`.
5. The GET serves the bytes or file on disk. For a `StreamContent`, it runs `write` instead.
   The GET does not call `content`.

### Ticket lifetime and limits

| State | Request | Expiration | Limit exceeded | Session ends |
| --- | --- | --- | --- | --- |
| Bytes or a path, not fetched | The first GET or HEAD serves the file or its headers and marks the ticket as fetched. | 10 minutes after creation (`DOWNLOAD_TTL`). | Drop the oldest ticket. | Drop the ticket. |
| Bytes or a path, fetched | A GET or HEAD can use the ticket again until it expires. | 1 minute after the first fetch (`FETCHED_TTL`). | Drop the oldest ticket. | Drop the ticket. |
| Stream, not claimed | The first GET claims the ticket and removes it. A HEAD returns headers without claiming the ticket. | 10 minutes after creation (`DOWNLOAD_TTL`). | Drop the oldest ticket. | Drop the ticket. |
| Stream, claimed | Another GET or HEAD returns 404. | No ticket remains. | No ticket remains. | Cancel the writer. |

A stream's HEAD response has no `Content-Length`.
The store checks expiration when it adds, looks up, or lists tickets.

- **Listed until fetched.** A response can be lost, for example when the browser reloads
  the page. The next response with a download marker lists the ticket again if the browser
  has not fetched it. `page.js` remembers which links it already followed.
- **Available after the first fetch.** A browser's download manager may send a second request
  for a file or its headers. The first fetch starts the shorter timeout. Later fetches do not
  extend it.
- **Limits.** Each session keeps at most `MAX_DOWNLOADS` tickets, including those for a `Path`
  or a `StreamContent`. `MAX_DOWNLOAD_BYTES` limits only the bytes kept in memory. Dropping a
  ticket for a `Path` does not delete the file.
- **Missing file or session.** The GET returns 404, not a redirect, so the browser does not save
  a page as the file. The link's `download` attribute keeps the current page open.

### Streaming

The app creates a `StreamContent` during the POST, in a job, or in its own code. If the writer
needs data from a view, read it before passing the `StreamContent` to `MainView.download`.
The download uses a ticket, like a file on disk. During the GET, `webcore/streaming.py` runs
`write`, which uses the data the app captured.

- **The writer must not read views.** ComposeUI does not enforce this rule. It is part of the
  `StreamContent` contract. A generator would not read the views when created. It would run when
  the GET reads its pieces, so the values in one file could come from before and after an edit.
- **Session and ticket.** A request must have both the session and its valid ticket to start the
  writer.
- **Once.** The first GET takes the ticket (`Downloads.take`): a writer can't run twice, and a
  second fetch answers 404. A `HEAD` doesn't take it.
- **A thread of its own.** `write` runs on a daemon thread. A long export would otherwise take
  one of the 40 threads that synchronous routes share in AnyIO's pool. The stream does not hold
  the session's lock while the writer runs.
- **Backpressure.** `DownloadSink` gathers the writes into pieces of 256 KiB
  (`DOWNLOAD_CHUNK_SIZE`), and cuts larger ones. The writer waits on a `threading.Condition`
  while 1 MiB (`MAX_QUEUED_BYTES`) waits to be sent. The answer reads the pieces on the event
  loop, woken by `call_soon_threadsafe`: it never blocks the loop. uvicorn waits for the socket
  to drain, so a slow browser slows the writer.
- **Cancel.** A browser that leaves, or the session's end (`WebSession.close`, through
  `streaming`), cancels the stream: the writer's next write raises `DownloadCanceledError`, and
  every one after. The answer then waits for the thread before it frees the session and its
  place, whatever cancels it meanwhile (`Stream.ended`): an anyio shield stops anyio's cancels,
  not asyncio's `task.cancel`, which uvicorn and then `asyncio.run` send as the server stops. A
  writer that doesn't write for a while holds them that long.
- **A server that stops.** uvicorn's graceful shutdown waits for the open answers before the
  lifespan closes the sessions, and tells the app nothing. So `run` gives uvicorn
  `WebSettings.shutdown_timeout` as `timeout_graceful_shutdown`, which the processes of a
  `--reload` server get too. Past it, uvicorn cancels the answers, and their `finally` cancels
  the streams. A writer that doesn't write still holds the stop until its next write.
- **Errors.** The answer waits for the first piece before it sends its headers. A writer that
  fails before it gets a 500, and the error is logged. One that fails after it raises
  `StreamFailedError`, which breaks the connection: the browser shows a failed download, not a
  short file.
- **Limits.** At most `WebSettings.max_download_streams` streams run at once on the server,
  and `max_session_download_streams` for one session (`StreamPlaces`, AnyIO `CapacityLimiter`s);
  the next wait. A stream takes its session's place first: one that waits for it holds none of
  the server's, so one browser that reads slowly can't take them all. A client that opens many
  sessions still can, as for `max_sessions`. The waiting answer notices a browser that left
  only at its first piece.
- **Held.** The answer holds the session (`held`): it isn't saved to disk, and doesn't expire,
  while the file is sent. A session is idle from its last request's end (`_Entry.is_expired`).
  The GET takes the ticket before its answer holds the session. The lookup of the GET counts as
  a request, so only a `session_idle` shorter than that gap could save the session meanwhile;
  the stream would then answer 404.
- **Not compressed.** `GZipMiddleware` would compress each piece, which takes time from the other
  sessions. The app's downloads (`/_composeui/download/`) skip it, the bytes and the files too.

### Why use POST and GET

The POST handles the click. `SameOriginMiddleware` checks its origin, and `PostOrder` waits
for earlier numbered POSTs, up to `ORDER_TIMEOUT`. A GET triggered by a click would not have
either check by default. A top-level GET from another site can carry the session cookie
(`SameSite=Lax`). It must not run a callback that changes the app, such as marking a study
as exported. An unnumbered GET could also run before a field edit that the page just sent.
The numbered Save form also waits up to `ORDER_TIMEOUT` for earlier POSTs. If the wait times
out, Save can continue before a missing POST arrives.

A ticket also lets a job or a direct call to `MainView.download` deliver a file when there is
no click response to carry it. The browser fetches all three kinds of download in the same way.

Letting a click stream directly from a GET would need separate checks and would still need
tickets for jobs and direct downloads. That alternative would require:

1. The origin check used for POSTs (`is_same_origin`).
2. A request number in the same sequence as the page's POSTs.
3. No HEAD or prefetch (`Sec-Purpose`), and a `<button>` rather than a prefetchable link.
4. The `takes_events` check.
5. A lock on the session for each read, as in `table_csv`.
6. A connection that closes if the writer fails after sending part of the file.

This would save one round trip only for clicks without `in_job`. Locking each read separately
would still allow the writer to read view values from before and after an edit.

### Pages opened in a new tab

`MainView.open_url` reaches the page the way a download does. A job or a callback can open a
URL when no click response carries it, and a response can be lost.

1. `WebMainRenderer.open_url` keeps the URL in the session's downloads, as an `OpenedUrl`,
   under a ticket of its own. It counts in `MAX_DOWNLOADS`, and keeps a session in memory
   until the page fetches it, as a file does.
2. `downloads_marker` adds a link per URL in `#cui-downloads`:
   `/_composeui/open/{ticket}`, hidden, with `target="_blank"` and the URL as its text.
3. `page.js` opens a blank tab once per ticket, sets its `opener` to `null`, then sends it to
   the link. The URL's page can't reach the app's page through `window.opener`.
4. `GET /_composeui/open/{ticket}` marks the ticket as fetched and answers a redirect (303) to
   the URL. A ticket of another session, or a file's ticket, gives 404, as a URL's ticket does
   on the download route. Each route takes only its own kind (`Downloads.take`,
   `Downloads.take_url`): a ticket of the other kind stays as it was, still listed.

The redirect sends the tab only to a URL that the app's code gave: a link of another site
can't choose the URL. `MainView.open_url` takes only `http` and `https` URLs. Not `mailto`:
its new tab would stay blank once the mail app opens.

A browser can refuse a tab that no click opened, as after a job: `window.open` then returns
`null`. The page shows the ticket's link, in a toast, for the user to click. A click opens the
tab, so `page.js` hides the link again. The next responses no longer list the ticket.
