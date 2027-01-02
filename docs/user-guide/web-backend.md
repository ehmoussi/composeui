# The web backend

The web backend serves the views as a web page instead of a window. To serve the app to other users,
read [Deploying](../deploying.md) too. With the `HelloMainView` of
[The composeui command](running-the-app.md#the-composeui-command), `run(HelloMainView)` serves
http://127.0.0.1:8000. Use `--host` and `--port` to change the address, and `--local` to serve only
yourself (see
[Open folders, files and pages for the user](users-computer-and-browser.md#open-folders-files-and-pages-for-the-user)).
`WebApplication(build_main_view=HelloMainView).run()` does the same.

The server renders the pages and updates them with [htmx](https://htmx.org/). When the user
edits a field, the page posts it. The response swaps in every part of the page that changed,
such as the status bar. It swaps the field that the user types in only when the app changes its
text or a view around it. The field then keeps the keys typed since its last post.

The app itself serves the styles ([daisyUI](https://daisyui.com/) on Tailwind), htmx, and
the scripts of charts, calendars, and maps. These assets work offline.
[Street-map tiles](../widgets/maps.md#tiles-and-network-access) come from OpenStreetMap, over
the internet. To do without, set `MapView.background` to a `TileServer` of your network, to
`CountryOutlines()` or to `None`. An application's own data downloads also need their data source.

For a fuller example, see [`src/examples/velib.py`](../../src/examples/velib.py)
(`uv run python -m examples.velib`). Its `create_app` builds a `WebApplication` without `run`,
for a server that you start yourself, such as `uvicorn examples.velib:create_app --factory`.

## How the web differs from a window

- **One app state per browser.** A signed session cookie gives each browser its own main
  view. The tabs of one browser share it, unless each tab has a session of its own (see
  [A session per tab](#a-session-per-tab)). A tab still on a page of an ended session, such as
  one from before the server restarted, reloads when the user acts on it. The reloaded page
  says why, such as "Your session ended". When the reload answered the user's action, such as
  a click or a typed value, a dialog says that the action wasn't done. Otherwise, a notice in a
  corner says why.
- **The network can lose a click.** The request of an action can fail, such as when the computer is
  offline or a proxy answers with an error. If no answer comes in the next second, a notice says
  that the server doesn't answer. When the network stops without closing the connection, the browser
  can report nothing for a long time. The page then waits without a notice, unless it also updates
  by itself, and the click can still reach the app once the network is back. After a failure, once
  the network is back, the page shows what the app has: a dialog that the lost click closed opens
  again, and a check box goes back. If the click never reached the app, the notice says so. The page
  doesn't send the click again: the user does it again, or not. A typed text stays in its
  field, and the page sends it again.
- **A page can outlive its server.** A page that updates by itself, such as during a job, asks the
  server again 2 seconds after a request that failed. After 5 failures in a row, about 8 seconds, a
  notice says that what the page shows may be out of date. It goes at the next answer. Once the user
  closes it, it stays away until the server answers again. A page that asks for nothing by itself
  can't know that the server stopped: it says so at the next action only. When the network stops
  without closing the connection, or when a callback of the app runs for long, no request fails. The
  same notice then shows once a request that the page sends by itself waited 30 seconds: up to a
  minute after the network stopped.
- **Each session wires its own views.** Connect the signals in the views'
  `__attrs_post_init__`, as the quickstart does: each session builds its views, so each gets
  its connections. Two other places also run once per session:
  - `app.connect(view=..., signals=[...])` records a connection on `app.main_view`, a
    template that no browser shows. The app replays it on the main view of every new
    session, and the callback gets the `view` and `main_view` of that session. So it raises
    `ValueError` for a view or a signal outside `app.main_view`, such as a standalone signal.
  - `WebApplication.setup_session(main_view)` runs for the main view of each new session.
    Override it in a subclass.
- **Models are per session too.** `run(..., build_model=..., setup_model=...)` builds one
  model per session. `WebModelApplication` takes them by keyword, with `build_main_view=`.
  `setup_model` wires the model to its main view, and callbacks that ask for `model` get the
  model of their session. Do not share a model between browsers. Each browser sees only what its
  own requests return, so the other browsers would show stale views.
- **Save and Open** download the state as a file and upload a file. The File menu is in the
  page header. Its shortcuts use Alt+Shift (Alt+Shift+S saves), because browsers keep the
  Ctrl shortcuts for themselves. Open uploads the file, then asks before it loses the unsaved
  changes or stops a calculation (see
  [Unsaved changes](saving-and-loading-state.md#unsaved-changes)).
- **Open has a limit that the app sets.** Open takes a study file of at most 5 MiB by default.
  Set another limit, in bytes, in the settings of the server:
  `run(..., web_settings=cui.WebSettings(max_study_size=50 * 1024 * 1024))`. The model's data can
  take 20 times this limit once unpacked, because a study file compresses it. Open says in a
  notification when a study is too large. Save still downloads such a study, which Qt and Textual
  can open. A warning then gives its size and the limit. The study doesn't count as saved: its
  changes stay unsaved, and the main view doesn't emit `saved`. A server of one user (`--local`)
  takes a study of any size.
- **A large study costs memory on the server.** The table rows that the views hold take the most:
  a study of 55 MiB of them took 800 MiB and 10 seconds to open. To open large studies, keep the
  rows in the model's database (see [A SQLite model](sqlite-model.md)), then raise `max_study_size`.
  Raise the proxy's limit too (see
  [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)). The model's
  data goes from the study's file to the database without staying in memory. The file is in the
  system's temporary folder until the study is open. While Open asks whether to discard the unsaved
  changes, the file stays there. On some systems, this folder is itself in memory (`tmpfs`): set
  `TMPDIR` to a folder on a disk.
- **Uploads have a limit that the app sets.** A user can upload a file of at most 5 MiB by
  default. The limit applies to a `PickFileAction`, a file path input, a table's file path
  cell, and a file upload. For an upload of several files, it limits their size together. Set
  another limit, in bytes, in the settings of the server, as for Open:
  `WebSettings(max_upload_size=200 * 1024 * 1024)`. A notification says when a file is too large,
  and the page does not send that file.
  A server of one user (`--local`, see
  [Open folders, files and pages for the user](users-computer-and-browser.md#open-folders-files-and-pages-for-the-user))
  takes files of any size, as Qt and Textual do.
  While an upload arrives, the server writes it to a file in the system's temporary folder, and
  then moves this file without another copy. The `TMPDIR` environment variable sets this folder
  on Linux and macOS. Raise the proxy's limit too (see
  [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)).
- **Uploads leave room on the disk.** `WebSettings.min_free_disk`, in bytes, is what uploads
  leave free in that folder: 1 GiB by default. Below it, the server stops writing the file, and
  a notification says that the server has no room. On a small disk, such as a small container, set
  a lower value, or the server refuses every upload. The server checks the free space, not what
  each user holds: one user can take the room down to this limit, and block the uploads of the
  others until that user's session ends. To keep uploads away from other data, point `TMPDIR` at
  a disk of its own. A full disk gives the same message. Open checks this limit only when
  `max_study_size` is above its default.
- **`--reload` restarts the server when a Python file under the current folder
  changes.** Use it for development. The new server process runs the program again (the
  script, or the `-m` module) with the same command line, to build its app again. The
  sessions stay: the stopping process saves each session's study (the view state, and the
  data of the model), with its study file and language. The next process opens it when
  the session's browser comes back. The page asks the server every second whether it
  restarted, and reloads by itself once it did, so it shows the changed code as you left
  it. When the saved state no longer fits the changed views, the session starts as a new
  one does.
- **Pages have their own address.** With a router (see
  [Pages](../widgets/organizing-the-window.md#pages)), each page is at `/<route>`, and `/` sends the
  browser to the first page. The toolbar of the pages is in the header. When the page changes, by
  the user or by code such as a job's callback, the browser's history gets the new address. So back,
  forward, bookmarks, and reloads land on that page. A route cannot be `_composeui`: the backend
  serves its own addresses under `/_composeui/`. An address that is no page's gives a 404 error, not
  the first page. A [page inside a page](../widgets/organizing-the-window.md#pages-inside-a-page) is
  at the routes of both, such as `/results/charts`. The address can hold filters and a table's sort
  too (see
  [Links that keep the state](../widgets/organizing-the-window.md#links-that-keep-the-state)).
- **Icons** are the image files that actions name (`action.icon = "icons/run.svg"`, the
  path that Qt reads). The backend serves them. An SVG icon is drawn in the color of the
  text, so it follows the light and dark themes: only its shape counts, as with a Lucide or
  Material icon. PNG, JPEG, GIF, WebP, and ICO files show as they are.
- **Changes without the user.** The page changes in response to the user's own actions, with three
  exceptions. A status bar message clears itself after its timeout. While [jobs](threads.md) run,
  the page shows what they change (see
  [Show a run sooner on the web](tasks.md#show-a-run-sooner-on-the-web)). A page also shows what the
  other sessions write to a [`shared` database](sqlite-model.md). For the last two, the page asks
  the server again and again, or keeps one request open, through which the server says when to ask.
  You set nothing for it. To put the app behind a proxy, see
  [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx).

## A session per tab

By default, the tabs of a browser share one session: what the user changes in one tab, the
other tabs show at their next request. Set `session_per_tab` to give each tab a session of its
own, for users who work on two studies side by side.

```python
import composeui as cui


@cui.define_view
class HelloMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(HelloMainView, web_settings=cui.WebSettings(session_per_tab=True))
```

- **The tab's address names its session.** The address ends with `tab=` and the session's id,
  such as `/results?tab=…`, after the page's query, if any. A reload, Back and Forward keep the
  session.
- **A new tab starts a new session.** So does a tab opened at the app's address, or from a link
  to a page without `?tab=`.
- **A copy of the address starts a new session too.** A duplicated tab, or the address pasted
  or opened from a bookmark, names the session of a tab that is still open. As its page loads,
  it asks the other tabs, and moves to a new session if one of them shows the session, on the
  same page with the same query. That tab
  then reloads its page, as the copy's load can change the session, such as the page it shows.
  A tab that the browser froze in the background doesn't answer: the two tabs then share the
  session.
- **The address alone opens nothing.** A session belongs to the browser whose cookie made it.
  Another browser at the same address, such as a colleague's, gets a new session. So does another
  user (see
  [Know the user behind a login proxy](../deploying/deploying-behind-a-proxy.md#know-the-user-behind-a-login-proxy)).
- **The browser must keep cookies.** A client that keeps none, such as a browser that refuses
  them or a script that checks the server, gets a page that says so. The server keeps no
  session for it.
- **Each tab holds its main view in memory** until its session ends, `session_ttl` after its
  last request, also once the user closed the tab. Each tab counts in `max_sessions`. Set
  `session_idle` to free the memory of the tabs left idle (see
  [Change the server's limits](../deploying/serving-the-app.md#change-the-servers-limits)).
- **A closed tab's work stays at its address only.** The app's address opens a new session, not
  the session of a tab that the user closed. Until that session ends, the browser's history
  opens it again, and so does a bookmark of its address.
- **The tabs of a browser have the same `browser_id`.** Label with it the work of each browser, as
  without a session per tab (see
  [Show a browser its own work](users-computer-and-browser.md#show-a-browser-its-own-work)).

Qt and Textual ignore the setting: each run of the app has one window.
