# Serving the app to other users

These sections are for the person who puts a web app where other people use it: on a network, or
behind a reverse proxy. [The web backend](../user-guide/web-backend.md) explains how the web app
works.

## Serve the app to other users

Read this section and the next three before other people use the app, on a network or behind a
reverse proxy: [How long sessions last](#how-long-sessions-last),
[Keep sessions on disk](#keep-sessions-on-disk), and
[What the server refuses](#what-the-server-refuses).

- **No login of its own.** The app has no users or passwords: anyone who reaches its address uses
  it. Before you give it an address that other people can reach, restrict the access in front of it,
  for example with a password in the reverse proxy (see
  [Deploy behind nginx](deploying-behind-a-proxy.md#deploy-behind-nginx)). To know who is logged in,
  let the proxy name the user (see
  [Know the user behind a login proxy](deploying-behind-a-proxy.md#know-the-user-behind-a-login-proxy)).
- **Single process only.** The sessions live in the memory of one server process. By default,
  a restart starts them all over. The server signs the session cookie with a key that it makes
  when it starts. So after a restart, each browser gets a new, empty session, and the work that
  its user did not save is lost. To keep the sessions, set `session_folder` (see
  [Keep sessions on disk](#keep-sessions-on-disk)).
- **The browser must keep cookies.** A cookie ties a browser to its session. A browser that
  refuses cookies, or whose cookies a proxy removes, gets a page that says that the app needs
  them, and no session. Let the proxy pass the `Cookie` and `Set-Cookie` headers on.

## How long sessions last

The server ends a session that nobody uses, and limits what the sessions take: their number, their
widgets, and their downloads.

- **A browser keeps its id longer than its sessions.** `MainView.browser_id` stays the same
  for `browser_ttl` after the browser's last visit (see
  [Show a browser its own work](../user-guide/users-computer-and-browser.md#show-a-browser-its-own-work)).
- **Sessions have limits.** You can change each limit (see
  [Change the server's limits](#change-the-servers-limits)). The server drops a session after an
  hour without use (`session_ttl`). It keeps at most 1000 sessions at a time (`max_sessions`). When
  it is full, a new browser gets an error (503) until a session ends, and the open sessions keep
  working. A session doesn't end while a request, such as a large download, is in progress. At most
  8 files that a [`StreamContent`](../widgets/download.md#large-files) writes are sent at once
  (`max_download_streams`), and 2 for one session (`max_session_download_streams`). A server that
  stops waits 5 seconds for the requests in progress (`shutdown_timeout`), then ends them.
- **A session keeps the widgets of the last three pages shown.** It makes those of the other pages
  again as they show, so that an app with many pages takes less memory. The views keep their
  values, and the page comes back as the user left it: the filter being written, the cell being
  edited, where a table is scrolled. `kept_pages` changes the number of pages, 2 or more, and `None`
  keeps them all, for example when the users go back and forth between many pages that take long
  to show. When two tabs share a session, a tab can show a page whose widgets the other tab's
  navigation freed: its next action reloads it, and the page says that the action was lost. It
  does not happen with [a session per tab](../user-guide/web-backend.md#a-session-per-tab).

## Keep sessions on disk

By default, the sessions are in memory only. On disk, idle sessions free their memory, and all of
them can survive a restart of the server.

- **Idle sessions can wait on disk.** Set `session_idle`, in seconds, for example
  `WebSettings(session_idle=300.0)`. The server then saves each session that is idle for that long
  to the system's temporary folder, and frees its memory. Its next request opens it again, and its
  page reloads on the same address: the action of that request is lost, and the user does it again.
  A link that downloads, such as a table's CSV or a chart's image, fails until the page reloads. The
  session keeps what a study keeps. It also keeps its study file, its language, the uploads of its
  path fields and upload views, the text of its consoles, and the `SESSION` fields (see
  [What a session keeps](../user-guide/saving-and-loading-state.md#what-a-session-keeps)). It leaves
  out the text of a [password field](../widgets/text-number-and-date-fields.md#password). What a
  callback set and a study doesn't hold, such as a label's text, an image or a table's
  `cell_styles`, comes back only if the app gives it again on `loaded`, or on `session_restored` for
  what depends on the `SESSION` fields. Sessions on disk don't count in `max_sessions`. At most 10
  000 are on disk (`max_saved_sessions`): past it, idle sessions stay in memory. A session on disk
  ends after `session_ttl` too, and the server removes the sessions on disk when it stops.
- **A session stays in memory while it holds what it can't save.** It stays while:
  - a job runs, or a request is in progress;
  - the page has a file of `MainView.download` to fetch, or a page of `open_url` to open;
  - a dialog is open;
  - a large table shows a source that the app gave other than on `loaded` or
    `session_restored`, for example from a file that the user chose (a source given on one of
    them comes back as the session wakes);
  - a console holds text, or an upload view holds a file, in a
    [list of views](../widgets/tabs-and-panes.md#a-list-of-views);
  - `MainView.can_hibernate` returns False. Override it when a session holds something that its
    views' state and its model's data don't, for example an object that a callback built. A
    study saves neither the attributes of a view that are not fields nor the variables of a
    callback: a session that wakes doesn't have them.
- **A page that follows the other sessions doesn't keep its session.** A page whose model holds a
  [shared database](../user-guide/sqlite-model.md#a-database-shared-by-every-session) shows the
  other sessions' writes: the server tells it of each one, or it asks every 2 seconds. Neither
  counts as the user's request: the session goes to disk after `session_idle`, and ends after
  `session_ttl`, as without them. While a job runs or a task repeats, the page asks as it does
  without a shared database, and this counts. Once the session is gone, the page stops following. It
  says so in a corner, in the app's language, with a link that reloads the page. To keep the session
  while its page is open, override `MainView.keeps_live`, for example for a board that the users
  watch without a click:

  ```python
  import composeui as cui


  @cui.define_view
  class BoardMainView(cui.MainView):
      def keeps_live(self) -> bool:
          return True  # the users watch the board without a click
  ```

  It can also return True only while one of the app's pages is shown.

- **Sessions can outlive a restart.** Set `session_folder` to a folder that the restart keeps,
  for example `WebSettings(session_folder="/data/sessions")`, on a volume in a container. Give
  the sessions a folder of their own: the server refuses to start on a folder that holds other
  files, which it could remove. The server then keeps the sessions there:
  - **As it stops,** it saves there each session in memory, within `max_saved_sessions`: past
    it, a session is lost.
  - **As it starts,** it reads the folder. The browser of a saved session keeps its cookie,
    signed with the key that the folder holds, even if the clock was set back meanwhile. Its
    next request opens the session, and its page reloads, as for a session on disk. A session
    comes back as it was saved. If the new code changed the views so that the save no longer
    fits, the browser gets a new session.
  - **With `session_idle`,** idle sessions wait in this folder instead of the temporary folder,
    so they also survive a crash. A crash loses the sessions in memory.

  A session comes back with what a session on disk keeps. The files uploaded to its path fields,
  upload views and table cells are kept in the folder too, so a new container or a reboot keeps
  them. A
  session that holds what it can't save (see "A session stays in memory" above) is lost at a
  restart: it would come back other than it was. So is a session that ended, for example with Exit.
  A session ends after `session_ttl` without a request, counted from its last request, also while
  no server runs. A main view that the app builds with arguments comes back once it overrides
  `MainView.build_initial_view` (see
  [A main view with arguments](../user-guide/saving-and-loading-state.md#a-main-view-with-arguments)). One server
  at a time uses a folder: a second one on the same folder stops with an error, also while the jobs
  of a stopped server's sessions still run. `--reload` keeps its own folder.
- **The session folder is secret.** It holds the key that signs the cookies, and what the
  users entered. Anyone who reads the folder can open any session in it. Anyone who writes in it
  can replace the key, or add a session of their own. On Linux and macOS, the server lets only
  its own user read the key and the sessions. Give the folder itself to that user alone, for
  reading and for writing.
- **Set `session_idle` when many sessions stay idle.** In memory, a session takes what its views
  and its model hold: about 0.4 to 1 MiB for an app of 20 pages without data. On disk, it takes
  about 83 KiB. With `session_idle`, the server's memory follows the users active in the last
  `session_idle` seconds, not all the open sessions. The first save costs a few MiB once, and
  the saves make some requests slower. So `session_idle` pays off from a few dozen idle
  sessions, for example in a public app, or when users leave their tab open. With a few users,
  keep it at `None`. The [benchmarks](../../benchmarks/README.md#the-long-running-benchmark) give
  the measures.

## What the server refuses

The server refuses the requests that could harm it, or that another site makes. Its headers also
tell the browser what the page may do. When users open the app at a name, set `allowed_hosts`.

- **Requests have a size limit.** The server refuses a request body larger than 6 MiB (413) before
  it reads it. A file upload's request can be `max_upload_size` plus 1 MiB, and Open's
  `max_study_size` plus 1 MiB. Both can be of any size on a server of one user (`--local`).
- **A crafted regular expression can stop the server for a long time.** A table's filter accepts
  regular expressions, and Python can take minutes or more on a crafted one. All the sessions
  wait until it ends. To refuse them, set `WebSettings(filter_patterns=False)`, or set the
  environment variable `COMPOSEUI_FILTER_PATTERNS` to `off`. The `.*` toggle of the filter
  editor then goes away, and a filter between slashes shows an error. A saved filter of this
  kind is dropped when it loads, and an app's own code that sets one gets a `FilterError`.
  `filter_patterns` applies to the web only, and the variable to every backend. The values
  `false`, `0` and `no` also refuse them. An app does not start with a value that it cannot read.
- **The server answers only the names that it knows.** It answers 400 to a request whose
  address names another host than `localhost`, an IP address, or a name that the app allows.
  Another site could otherwise point its own name at the server's address, and reach the app
  from the user's browser (DNS rebinding). Before users open the app at a name, such as
  `app.example.org` behind a reverse proxy or `mypc.local` on a network, allow that name. Set
  `WebSettings(allowed_hosts=("app.example.org",))`, or set the environment variable
  `COMPOSEUI_ALLOWED_HOSTS` to the names, separated by commas. The variable adds its names to
  those of `allowed_hosts`, and a name given to `--host` is allowed too. Give each name without
  its port. The name `*` allows every name, which lets other sites reach the app again. An app
  does not start with a name that it cannot read. The server logs a request that it refuses,
  with the name to allow, at most once every 10 seconds.
- **Only the app's own pages change a session.** The server refuses a POST from another
  origin (403), as protection against cross-site request forgery. Another origin includes
  another port of the same host. The browser tells the origin in its `Sec-Fetch-Site`,
  `Origin`, or `Referer` header. A request without any of them is refused. Behind a reverse
  proxy, keep these headers and the `Host` header as the browser sent them.
- **No page of the app shows in a frame,** not even in a frame of the app's own site. This
  stops another site from showing the app in a hidden frame to get the user's clicks
  (clickjacking). Every response sends `frame-ancestors 'none'` in its
  `Content-Security-Policy`, and `X-Frame-Options: DENY`.
- **The page runs only the app's own script files.** The same `Content-Security-Policy`
  refuses inline scripts and code that htmx would evaluate. If a text ever got past the
  escaping, the browser would not run it. The page loads scripts, styles, and images only
  from the app. A map also asks OpenStreetMap for its tiles. The page allows inline `style`
  attributes, which run no code. A widget with a script of its own, or a map with another
  `TileServer`, can need more, such as images of another site. The page allows only what the app
  agrees to in `WebSettings(page_needs=...)` (see
  [Ask for what the page refuses](../user-guide/javascript-widgets.md#ask-for-what-the-page-refuses)).
- **Other headers.** Every response also sends `X-Content-Type-Options: nosniff`, so the
  browser keeps to the content type of each file, and `Referrer-Policy: same-origin`, so the
  addresses of the app are not sent to other sites.

## Change the server's limits

Give the limits of the web server to `run` as a `WebSettings`. Each field that you leave out
keeps its default. Qt and Textual ignore the settings, so the same app runs on every backend.

```python
import composeui as cui


@cui.define_view
class HelloMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        HelloMainView,
        # for users who keep the page open all day: their sessions wait on disk while idle
        web_settings=cui.WebSettings(session_ttl=8 * 3600.0, session_idle=300.0),
    )
```

The API reference of [`WebSettings`](../api/application.md) describes each field, and when to
change it. A `WebApplication` or a `WebModelApplication` takes them as `settings=`.
