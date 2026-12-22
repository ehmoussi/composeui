# The user's computer and browser

An app can open folders, files, and pages for its user. On the web, it also knows the user's
browser and time zone.

## Open folders, files and pages for the user

The same app can run on the user's computer or on a server that the user reaches from their
own. The backend alone doesn't tell which. A web server on `localhost` can share the user's
files, and a Textual app over SSH can't open their file manager. `MainView` has actions that
adapt to where the app runs:

- **`open_folder(path)`** opens the folder in the user's file manager. In WSL, Windows'
  Explorer opens it.
- **`open_file(path)`** opens the file in the app that the user's desktop opens it with. With
  `download=True`, where the desktop is out of reach, the user gets the file
  (`MainView.download`) instead.
- **`open_url(url)`** opens the page in the user's browser, in a new tab on the web. Only
  `http` and `https` URLs open: another raises `ValueError`.
- **`display_path(path, roots=())`** gives the text that names a path for the user: the whole
  path where the user shares the app's files. Elsewhere, a path inside one of `roots` shows
  from that root, its name first (`results/run-3`), else the name alone.

Where an action can't work, the page tells the user why (`notify`), and the app goes on. A
folder that isn't there, or a file manager that doesn't start, shows an error the same way.
Call the actions on the main thread, for example from a button's `clicked` or a job's
`finished`.

```python
from pathlib import Path

import composeui as cui

RUNS = Path("runs")


@cui.define_view
class RunView(cui.MainView):
    folder: cui.LabelView = cui.child(cui.LabelView)
    open_button: cui.ButtonView = cui.child(cui.ButtonView, text="Open folder")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        run_folder = RUNS / "run-3"
        self.folder.text = self.display_path(run_folder, roots=[RUNS])
        # a button that can't work is hidden, rather than refused at each click
        self.open_button.is_visible = self.client.can_open_on_desktop
        self.open_button.clicked.connect(lambda: self.open_folder(run_folder))
```

`MainView.client` says what the app can do for its user, a `ClientCapabilities` from
`composeui.core.client`:

- **`shares_files`**: a path in the app is the same path for the user.
- **`can_open_on_desktop`**: `open_folder` and `open_file` reach the user's desktop.
- **`multi_user`**: several people may use this process at once. It says how the app is
  deployed, not who the user is.

Read it only to hide or change a control, as for `renders`: the actions adapt by themselves.
It is set before the app builds its main view. Each backend sets it:

| Backend | `shares_files` | `can_open_on_desktop` | `multi_user` |
| --- | --- | --- | --- |
| Qt | yes | yes | no |
| Textual, in a local terminal | yes | yes | no |
| Textual over SSH or `textual-serve` | yes | no | no |
| The web (`ClientCapabilities.served()`) | no | no | yes |
| The web with `--local` (`ClientCapabilities.local()`) | yes | yes | no |

On the web, `open_url` opens a new tab, whatever `client` says. A browser can refuse a tab
that no click opened, for example after a job: the page then shows the URL as a link, which
the user clicks. Textual served by `textual-serve` opens a tab of the user's browser too. Over
SSH, Textual shows the URL above the page, for the user to open.

Nothing in a request tells that a web server runs on the user's own computer: a container on
`localhost` has its own files, and behind a reverse proxy every request comes from
`127.0.0.1`. So the person who starts the server says it. To serve only yourself, on a
computer that only you use, outside a container, add the `--local` option. Only the web backend
takes it: Qt and Textual refuse it.

```bash
uv run python app.py --backend web --local
```

An app can set it in its code instead, with `WebSettings(client=ClientCapabilities.local())` (see
[Change the server's limits](../deploying/serving-the-app.md#change-the-servers-limits)). `--local`
replaces the app's `client` setting. A web server of one user then works as on the desktop:

- `open_folder` opens the user's file manager, and `display_path` shows the whole path.
- Uploads take files of any size (see
  [How the web differs from a window](web-backend.md#how-the-web-differs-from-a-window)). Open still
  takes a study of at most 5 MiB, and one choice still takes at most 100 files.
- The server refuses to start with a `--host` that other computers reach, such as `0.0.0.0`.
  The app refuses the settings of a server behind a proxy: a login proxy's `user_header`, and
  host names in `allowed_hosts` or `COMPOSEUI_ALLOWED_HOSTS`.

Never use `--local` on a shared server, nor behind a reverse proxy such as nginx, an SSH tunnel
or a forwarded port: the server can't always detect them, and anyone who reaches it could upload
files of any size. On a
computer that other people use too, such as the login node of a cluster, they can reach
`127.0.0.1` too. A main view that no app runs, for example in a test, takes
`ClientCapabilities.local()`.

## Show a browser its own work

`MainView.browser_id` is a lasting id of the user's browser on the web. Label with it what the
app keeps for all its users, such as the studies that each browser opened, to show each
browser its own work first.

```python
import composeui as cui

#: the studies that each browser opened, by its id: a shared database in a real app
STUDIES = {"Ann's browser": ["beam.comm"]}


@cui.define_view
class StudiesView(cui.MainView):
    own: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        studies = STUDIES.get(self.browser_id, [])
        self.own.text = ", ".join(studies) if studies else "No study opened yet."
```

On the web, the id is in the session cookie, beside the session's own id:

- **Every tab of a browser has the same id.** So has each of its sessions: a session ends after
  `session_ttl` without a request, and the browser's next session keeps the id.
- **The id lasts `browser_ttl` after the browser's last visit**, 14 days by default, or
  `session_ttl` if it is longer. Each visit starts it again. A browser keeps a cookie at most
  400 days, so the id lasts 400 days at most. Set `WebSettings(browser_ttl=365 * 24 * 3600.0)`
  to keep it a year, and `session_ttl` short to free the memory of idle sessions (see
  [Change the server's limits](../deploying/serving-the-app.md#change-the-servers-limits)).
- **A restart keeps the id with `session_folder`,** and in development with `--reload`.
  Otherwise, the server signs the cookies with a new key, and every browser gets a new id.
- **Another browser gets another id.** So do a private window and a browser that cleared its
  cookies. Let the user show the work of every browser too.

On Qt and Textual, `browser_id` is the name of the account that runs the app
(`getpass.getuser()`). Each user of a terminal app served by `textual-serve` or a shared SSH
account has the same id.

The id is not a user, and doesn't prove one: never grant access by it. To know the user, see
[Know the user behind a login proxy](../deploying/deploying-behind-a-proxy.md#know-the-user-behind-a-login-proxy): each user of a
browser then gets their own id. It is not secret
either, and an app can show it: it doesn't open the session. ComposeUI never removes what the
app labels with it. The app decides when to remove the work of a browser that no longer comes.

## Show times in the user's time zone

`MainView.time_zone` is the time zone to show the user times in. Keep each time with its time
zone, and give `time_zone` to `astimezone` as you show it:

```python
from datetime import datetime, timezone

import composeui as cui

#: when the last run started: a time of a database in a real app
STARTED = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


@cui.define_view
class RunView(cui.MainView):
    started: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.started.text = f"Started at {STARTED.astimezone(self.time_zone):%H:%M}"
```

For this run, a user in Paris reads 10:00, and a user in New York reads 04:00, from the same
web server.

- **On the web, it is the browser's time zone**, such as `ZoneInfo("Europe/Paris")`. The first
  page that a browser opens loads twice: the first load only asks the browser for its time zone.
  The browser keeps it in a cookie that the user can change: never grant access by it.
- **On Qt and Textual, it is `None`**, which `astimezone` takes as the time zone of the computer
  that runs the app. Over SSH or with `textual-serve`, that is the server's: a terminal doesn't
  tell its user's time zone.
- **It is `None` on the web too when the browser gives no time zone that the server knows**, for
  example when it runs no script. The times are then the server's.
- **It stays the same for a session.** A user who travels gets the new time zone with their next
  session, or when their session
  [comes back from the disk](../deploying/serving-the-app.md#keep-sessions-on-disk).
- **Don't give it to `datetime.now`.** `datetime.now(None)` has no time zone. For the time now,
  write `datetime.now(timezone.utc).astimezone(self.time_zone)`.

ComposeUI's own views don't convert times. A [chart](../widgets/chart-axes.md#dates-and-times) shows
them in UTC, and a table shows them as the app gives them.
