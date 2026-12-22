# Running the app

An app starts on one backend. In development, it reloads the changed code. On the web, it serves
each browser its own session.

## Backends

`run(MainViewClass)` starts the app with the backend that `--backend` names: `qt`,
`textual`, or `web`. The web is the default. Each backend needs its extra:

| `--backend` | Extra | Shows the app |
| --- | --- | --- |
| `qt` | `pyside6` | In a window |
| `textual` | `tui` | In a terminal |
| `web` | `web` | In a web page |

Without `--backend`, the `COMPOSEUI_BACKEND` environment variable picks the backend. An
app can change its default with `run(MainViewClass, default_backend=RendererType.QT)`.

`run` imports only the backend that you choose. Without the extra of that backend, `run`
stops, and says which extra to install, for example `pip install "composeui[web]"`. `run`
leaves the rest of the command line to the app (`--help` lists it). Every app takes `-f FILE`,
a [study](core-concepts.md#studies) to open at the start, and `--language`, the
language of its [texts](translation.md). `run(MainViewClass, services=[...])` starts the app's
[services](threads.md#services-of-the-app). To always start one backend,
build its application yourself, for example `QtApplication(build_main_view=HelloMainView).run()`.

Every application takes a function it can call without arguments to build the main view.
On the web, it calls the function for each new session. If the main view's constructor needs
arguments, pass a function that supplies them, as in
[A main view with arguments](saving-and-loading-state.md#a-main-view-with-arguments).

- **In development,** `--reload` runs the changed code each time that you save a Python
  file. See [Reloading the app on a change](#reloading-the-app-on-a-change).
- **On the web,** each browser gets its own session, and the server protects the pages from
  other sites. Read [Serve the app to other users](#serve-the-app-to-other-users) before
  other people use the app.

### The composeui command

The `composeui run` command starts an app from a Python file, and reloads the app on a change. The
file needs no `run` call:

```python
import composeui as cui


@cui.define_view
class HelloMainView(cui.MainView):
    label: cui.LabelView = cui.child(cui.LabelView, text="Hello")
```

```bash
composeui run hello.py                 # the web, reloading on a change
composeui run hello.py --backend qt    # what follows the file goes to the app
composeui run hello.py --help          # lists the app's options
composeui run --no-reload hello.py     # the command's own option goes before the file
```

The command runs the file as `python hello.py` does, so `__name__` is `"__main__"`. Then:

- **When the file starts an app,** for example with `run`, that app runs. A file with a model
  starts its app in this way: `run(HelloMainView, build_model=HelloModel)`.
- **When the file starts no app,** the command starts the `MainView` class that the file defines.
  A class that the file only imports does not count. With no class or with several, the command
  stops and says why. With several, call `run` with one of them.

The command reloads the Python files under the current folder, as `--reload` does (see
[Reloading the app on a change](#reloading-the-app-on-a-change)). The app of a file outside that
folder starts, but it does not reload, and the command logs a warning.

Reloading is for development. Before other people use the app, read
[Serve the app to other users](#serve-the-app-to-other-users).

`composeui translations app.py` checks the app's translation catalogs against its code. See
[Checking the catalogs](translation.md#checking-the-catalogs).

### Adapt the views to the backend

The app knows its backend before it builds its main view. So the views can adapt to it as
they are built:

- **`renders(view_type)`** tells whether the backend shows views of that type. For example,
  Textual shows no `MapView`, and an app can show a table of the points instead. If the app
  tries to show a view that the backend does not support, ComposeUI leaves it out and logs a
  warning.
- **`current_backend()`** gives the backend, a `RendererType`, for what depends on it in
  another way, such as a hint that names a mouse action.

Prefer `renders`: its answer stays right when a backend adds a renderer. Both come from
`composeui.core.application`. To open a folder or show a path, don't test the backend: use
the actions of
[Open folders, files and pages for the user](#open-folders-files-and-pages-for-the-user).

```python
import composeui as cui


@cui.define_view
class PickupsView(cui.MainView):
    hint: cui.LabelView = cui.child(cui.LabelView)
    map: cui.MapView = cui.child(cui.MapView)
    table: cui.TableView = cui.child(cui.TableView, headers=["Latitude", "Longitude"])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # a backend that draws no map shows a table of the points instead
        self.table.is_visible = not cui.renders(cui.MapView)
        if cui.current_backend() is cui.RendererType.TEXTUAL:
            self.hint.text = "Select a row, then press Enter to open it."
        else:
            self.hint.text = "Double-click a row to open it."


main_view = PickupsView()  # built outside an app, e.g. in a test: no backend
assert main_view.table.is_visible
```

Before an app is built, for example in a test that builds the main view itself,
`current_backend()` is `None` and `renders` is `False`.

## The app's look

Set the app's colors for every backend, let the user pick light or dark, and style the Qt app. For
the web, see also [Change the look of the web app](#change-the-look-of-the-web-app).

### Give the app its own colors

Give a `Theme` to `run` as `theme` to show the app in your colors on each backend. A `Palette`
holds the colors of the light theme or of the dark theme.

```python
import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(
            light=cui.Palette(primary="#0b5cad", primary_content="#ffffff", error="#b42318"),
            dark=cui.Palette(primary="#6ea8ff", primary_content="#0a1a2f"),
            font='"Inter", sans-serif',
        ),
    )
```

- **The colors.** Each color is `#rrggbb` or `oklch(L C H)`. A `*_content` color is the text on
  its color, such as a primary button's text on `primary`. `error`, `warning`, `success` and
  `info` color the invalid fields, the danger buttons, the labels of these roles, and the logs.
  On Qt and the web, they color the badges and the marks of the tables and the trees too.
  Each value that you leave out keeps ComposeUI's.
- **Readable colors.** When a palette sets a text color or its background, the two must have a
  contrast of at least 4.5:1, the WCAG AA level for text. If one of the two is left out,
  ComposeUI's color is used for it. A pair below 4.5:1 raises `ValueError` and names the two
  colors.

Each backend shows what it can of the theme:

- **Qt** takes the colors and the font, ComposeUI's Hanken Grotesk when the theme sets none. With
  a theme, it draws the widgets in its Fusion style:
  the native styles of Windows and macOS leave out some of the colors. It takes the dark palette
  when the system's color scheme is dark, else the light one, and changes it when the scheme
  changes, unless the user picks Light or Dark (see
  [Let the user pick light or dark](#let-the-user-pick-light-or-dark)). Error labels use the
  base text color if the error color has too little contrast. Danger buttons use
  `error_content` on `error`, with black or white text if needed for contrast. The window
  takes `base_200`, but nearer `base_content` when `base_200` is too dark for Fusion's
  outlines and too near `base_100` for the fields to stand out, as in ComposeUI's dark
  palette: the drop-down lists, the checkboxes, the progress bars and the sliders would then
  blend in. It stays on `base_200` when `base_100` is nearer `base_content`, and goes no
  further than the text, and each color of a text that reads on `base_200` (`error`,
  `warning`, `success`, `primary`, `secondary`), reads on it at 4.5:1.
- **Qt's corners and borders.** When the theme sets a corner or `border`, Qt takes them too, and
  ComposeUI's web values for the ones left out. `radius_field` rounds the fields, the drop-down
  lists and the buttons, `radius_box` the groups, and `radius_selector` the checkboxes, also
  those of the lists and the tables. A `rem` or an `em` is the size of the app's font. The
  checkboxes are smaller than on the web, and their corners are smaller in proportion. The
  menus and the windows keep square corners. The theme then gives Qt a stylesheet for the whole
  app, and Qt takes about twice as long to make each widget.
- **Textual** takes the colors of each palette as two themes of its own, `app-dark` and
  `app-light`. The app starts in `app-dark`, and the user picks the other one in the command
  palette (Ctrl+P). Textual picks each text's color itself, so it reads no `*_content` color,
  and no `neutral` or `info`. A terminal has no font or corners to change.
- **The web** takes all of the theme, the corners and borders too. See
  [Change the look of the web app](#change-the-look-of-the-web-app).

Without a theme, Qt keeps its native style and colors, and Textual its own themes. The API
reference of [`Theme`](../api/theme.md) describes each field.

### Let the user pick light or dark

A `ThemeMenu` field of the main view lets the user show the app in its light or dark colors, or
in the system's scheme. Its entries are Light, Dark and System, the one shown checked:

```python
import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    theme_menu: cui.ThemeMenu = cui.child(cui.ThemeMenu)


if __name__ == "__main__":
    cui.run(StudioMainView)
```

- **The choice.** `scheme` holds it, a `ColorScheme` of `composeui.core.view`: `LIGHT`, `DARK`,
  or `SYSTEM`, the default. The user's entry sets it, and the app can set it too, for example
  `main_view.theme_menu.scheme = ColorScheme.DARK`.
- **Not study data.** The scheme is not saved, loaded, or reset with the study. The app starts
  in the system's scheme each time.

Each backend shows the choice in its own way:

- **Qt** shows the menu in the menu bar. Light and Dark stay when the system's scheme changes,
  and System follows the system again. With a `Theme`, the app takes the palette of the scheme
  on every platform. Without one, Qt's own widgets take it where the platform lets the app
  choose, as on Windows and macOS, but not on every Linux desktop.
- **Textual** has no menu bar: the user picks a theme in the command palette (Ctrl+P), and
  `scheme` follows it. A `scheme` set by the app shows `app-light` or `app-dark`, or Textual's
  `textual-light` or `textual-dark` without a `Theme`. A terminal tells no scheme of its own:
  System shows the dark theme, which Textual starts in.
- **The web** shows nothing for it: the header always has a Theme menu, and the browser keeps
  the user's choice. A `scheme` set by the app changes nothing there.

| Qt |
| --- |
| ![The menu offers Light, Dark and System with System selected](../images/widgets/ThemeMenu-qt.png) |

### Change the look of the Qt app

Give the rest of the Qt app's look to `run` as a `QtStyle`: its `stylesheets` add Qt style
sheet (QSS) rules of your own, from a `folder` that holds them with their fonts and images.
Textual and the web ignore the `QtStyle`. The colors, the corners and the font of every backend
stay in the `theme` (see [Give the app its own colors](#give-the-app-its-own-colors)).

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(radius_field="0.25rem", font='"Inter", sans-serif'),
        qt_style=cui.QtStyle(folder=Path("style"), stylesheets=("studio.qss",)),
    )
```

with `style/studio.qss`:

```css
QPushButton { padding: 6px 16px; font-weight: bold; }
QLineEdit { background-image: url("images/field.png"); }
```

- **The stylesheets.** Qt takes them after the theme's stylesheet, in their order, so their
  rules win. They select the widgets by their Qt class, such as `QPushButton`, and a frame of
  a `Tone` by its tone, such as `QGroupBox[cuiTone="error"]`. A widget's own stylesheet still
  wins over them: an invalid field and a danger button keep the theme's error color. A color
  that they give to a widget wins over the color that ComposeUI gives to it through the
  palette, such as a caption's muted text.
- **The color scheme.** Qt reads a `palette(...)` color, such as `palette(highlight)`, once.
  So the app sets its stylesheets again when the system's color scheme changes, and a
  `palette(...)` color follows the light or the dark palette.
- **The files of the folder.** A stylesheet names an image of the folder by its path from the
  stylesheet's own folder, such as `url("images/field.png")`. Qt would read a relative path
  from the folder where the app runs, so the app gives Qt the image's full path. The app loads
  each `.ttf` and `.otf` font file of the folder before it starts, for a `font-family` rule or
  the theme's `font`. It loads no hidden file.
- **The checks at start.** Qt leaves out what it can't load without a message. So the app
  refuses to start when a stylesheet or a font file is missing or broken, when a stylesheet
  uses `@import`, or when it names in `url(...)` an address, a full path, or a file out of
  the folder. List each stylesheet in `stylesheets` instead of importing it.
- **A change of the stylesheets.** The app reads them as it starts. With `--reload`, it reads
  them again when a Python file changes, and starts in a new process if they changed.
- **The cost.** With a stylesheet for the whole app, Qt takes about twice as long to make each
  widget, as with a theme's corners.

A `QtApplication` or a `QtModelApplication` takes the style as `style=`. The API reference of
[`QtStyle`](../api/qtstyle.md) describes each field.

## The user's computer and browser

An app can open folders, files, and pages for its user. On the web, it also knows the user's
browser and time zone.

### Open folders, files and pages for the user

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

An app can set it in its code instead, with
`WebSettings(client=ClientCapabilities.local())` (see
[Change the server's limits](#change-the-servers-limits)). `--local` replaces the app's
`client` setting. A web server of one user then works as on the desktop:

- `open_folder` opens the user's file manager, and `display_path` shows the whole path.
- Uploads take files of any size (see
  [How the web differs from a window](#how-the-web-differs-from-a-window)). Open still takes a
  study of at most 5 MiB, and one choice still takes at most 100 files.
- The server refuses to start with a `--host` that other computers reach, such as `0.0.0.0`.
  The app refuses the settings of a server behind a proxy: a login proxy's `user_header`, and
  host names in `allowed_hosts` or `COMPOSEUI_ALLOWED_HOSTS`.

Never use `--local` on a shared server, nor behind a reverse proxy such as nginx, an SSH tunnel
or a forwarded port: the server can't always detect them, and anyone who reaches it could upload
files of any size. On a
computer that other people use too, such as the login node of a cluster, they can reach
`127.0.0.1` too. A main view that no app runs, for example in a test, takes
`ClientCapabilities.local()`.

### Show a browser its own work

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
  [Change the server's limits](#change-the-servers-limits)).
- **A restart keeps the id with `session_folder`,** and in development with `--reload`.
  Otherwise, the server signs the cookies with a new key, and every browser gets a new id.
- **Another browser gets another id.** So do a private window and a browser that cleared its
  cookies. Let the user show the work of every browser too.

On Qt and Textual, `browser_id` is the name of the account that runs the app
(`getpass.getuser()`). Each user of a terminal app served by `textual-serve` or a shared SSH
account has the same id.

The id is not a user, and doesn't prove one: never grant access by it. To know the user, see
[Know the user behind a login proxy](#know-the-user-behind-a-login-proxy): each user of a
browser then gets their own id. It is not secret
either, and an app can show it: it doesn't open the session. ComposeUI never removes what the
app labels with it. The app decides when to remove the work of a browser that no longer comes.

### Show times in the user's time zone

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
  session, or when their session [comes back from the disk](#keep-sessions-on-disk).
- **Don't give it to `datetime.now`.** `datetime.now(None)` has no time zone. For the time now,
  write `datetime.now(timezone.utc).astimezone(self.time_zone)`.

ComposeUI's own views don't convert times. A [chart](../widgets/charts.md) shows them in UTC, and a
table shows them as the app gives them.

## Reloading the app on a change

Use `--reload` for development, on every backend: the app runs the changed code when a
Python file under the current folder changes. The web restarts its server (see
[Web backend](#web-backend)). On Qt and Textual, the process that you start does not show
the app. That process runs the program again in a child process, with the same command
line, and the child shows the app.

On Qt:

- **On a change of the app's code that keeps the theme,** the window stays open at its place
  and size. The app saves the study (the view state and the model's data). Then it runs the program
  again in the same process, with the program's modules imported again, and shows the new
  main view in the window. The new main view opens the study, and keeps its study file and
  the language shown.
  When the saved state no longer fits the changed views, for example after you rename a
  field, the new main view starts as the app starts.
- **When the changed code fails,** for example on a syntax error, the window keeps the
  previous code, and the error is logged. The next change runs the code again.
- **On a change of the theme or ComposeUI's own code,** the app saves the study and stops.
  A new child process opens the study and shows its window. A running app cannot
  import ComposeUI again, because its objects keep the old classes. An app that does not
  answer within 5 seconds, for example while it is busy, is terminated, and its state
  since the previous change is lost. While a dialog is open, the app runs the changed code
  once it closes.
- **On a change while the app starts,** before its window takes your input, a new child
  process starts at once with the changed code. Textual does the same.
- **When you close the window,** the program ends.

On a change of the app's code, the app builds a new model before it closes the previous
one. The previous model stays open until the new main view shows, because the window keeps
the previous code if the changed code fails. So for a moment, two models are open. Most
models allow it: the SQLite model, for example, works on its own copy of the data. A model
that takes something only one user can hold, for example a locked file, a network port, or
an instrument's connection, cannot: the new model fails to open it while the previous model
holds it. Then every change fails as the changed code does, and the window keeps the
previous code. For such a model, start the app again yourself after a change.

On Textual, the app saves the study and exits on every change, and a new child process
starts and opens the study. So the terminal shows the app again as you left it, with the
same study file and language. Quit the app, for example with Ctrl+Q, to end the program.

On every backend, the study brings back the values that you left in the app. A value that you
change in the code goes first: when the initial value of a field changes, the field takes the new
value, for example the `shapes` of a `DrawingView`. The other fields keep their values. Only the
values that the view class sets count. A value that a function sets after it builds the main view
does not count, and a value that a callback computes does not change until the callback runs. To
show such a value again, connect the callback to the `loaded` signal of the main view.

The program runs again on every change, so code that it runs at the start, such as a
log's setup, runs again too. Start the program with `composeui run`, as a script, or with `-m`,
for example `uv run python -m examples.pipeform --backend qt --reload`. With the `reload` extra
(`watchfiles`), the system reports the changes. Without it, the backends check the files
at a fixed interval. They also check them for a project on a Windows drive under WSL
(`/mnt/c/...`), as the system does not report those changes. Set
`WATCHFILES_FORCE_POLLING` to choose for the web yourself.

## Logging

ComposeUI writes its log messages to the standard output, with the date and time. Call `get_logger`
with a name to write the messages of your app in the same way:

```python
import composeui as cui

LOGGER = cui.get_logger("myapp")


def save_results() -> None:
    LOGGER.debug("Writing the results")
    LOGGER.info("Results saved")
```

When the app runs, it shows the `info` messages and above. These options of every app show more:

| Option | Shows |
| --- | --- |
| `--log` | The `debug` messages of ComposeUI and of the loggers of `get_logger` |
| `--log-signals` | Each signal that is emitted |
| `--log-reactivity` | Changed inputs, how many reactions watch them, and what caused each timed run |
| `--debug` | All of the above |

Use `--log-signals` and `--log-reactivity` together to trace both. See
[Debug a method's inputs](reactive-methods.md#debug-a-methods-inputs) for what the trace shows.

The result of `get_logger` is a standard `logging.Logger`. Add a handler to it to write its messages
to a file too.

Textual draws the app on the terminal. So while a Textual app runs, from its start, ComposeUI writes
these messages to `composeui.log` in the current folder. Use `--log-file FILE` to choose another
file. ComposeUI creates the file with the first message, and shows its path when the app exits. At 5
MiB, the file starts again, and the previous content moves to `composeui.log.1`.

The app refuses to start with a `--log-file` that it cannot write. If it cannot write
`composeui.log`, the app starts, shows a warning, and does not keep the messages. ComposeUI does not
change a handler that your app adds: a handler that writes to the terminal draws over the app.

## Web backend

The web backend serves the views as a web page instead of a window.
`run(HelloMainView)` serves http://127.0.0.1:8000. Use `--host` and `--port` to change
the address, and `--local` to serve only yourself (see
[Open folders, files and pages for the user](#open-folders-files-and-pages-for-the-user)).
`WebApplication(build_main_view=HelloMainView).run()` does the same.

The server renders the pages and updates them with [htmx](https://htmx.org/). When the user
edits a field, the page posts it. The response swaps in every part of the page that changed,
such as the status bar. It never swaps the field that the user types in.

The app itself serves the styles ([daisyUI](https://daisyui.com/) on Tailwind), htmx, and
the scripts of charts, calendars, and maps. These assets work offline.
[Street-map tiles](../widgets/maps.md#tiles-and-network-access) still need internet access unless
`MapView.tiles` is `False`. An application's own data downloads also need their data source.

For a fuller example, see [`src/examples/webhello.py`](../../src/examples/webhello.py)
(`uv run python -m examples.webhello`), and `pipeform.py` with `--backend web`.

### How the web differs from a window

- **One app state per browser.** A signed session cookie gives each browser its own main
  view. The tabs of one browser share it, unless each tab has a session of its own (see
  [A session per tab](#a-session-per-tab)). A tab still on a page of an ended session, such as
  one from before the server restarted, reloads when the user acts on it. The reloaded page
  says why, such as "Your session ended". When the reload answered the user's action, such as
  a click or a typed value, a dialog says that the action wasn't done. Otherwise, a notice in a
  corner says why.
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
  Ctrl shortcuts for themselves. A study can be at most 5 MiB, and a notification says when a
  file is too large. Open uploads the file, then asks before it loses the unsaved changes or
  stops a calculation (see [Unsaved changes](saving-and-loading-state.md#unsaved-changes)).
- **Uploads have a limit that the app sets.** A user can upload a file of at most 5 MiB by
  default. The limit applies to a `PickFileAction`, a file path input, a table's file path
  cell, and a file upload. For an upload of several files, it limits their size together. A
  main view
  sets another limit in `max_upload_size`, in bytes, such as `max_upload_size = 200 * 1024 *
  1024`. A notification says when a file is too large, and the page does not send that file.
  A server of one user (`--local`, see
  [Open folders, files and pages for the user](#open-folders-files-and-pages-for-the-user))
  takes files of any size, as Qt and Textual do.
  While an upload arrives, the server writes it to a file in the system's temporary folder, and
  then moves this file without another copy. The `TMPDIR` environment variable sets this folder
  on Linux and macOS. Raise the proxy's limit too (see
  [Deploy behind nginx](#deploy-behind-nginx)).
- **Uploads leave room on the disk.** A main view's `min_free_disk`, in bytes, is what uploads
  leave free in that folder: 1 GiB by default. Below it, the server stops writing the file, and
  a notification says that the server has no room. On a small disk, such as a small container, set
  a lower value, or the server refuses every upload. The server checks the free space, not what
  each user holds: one user can take the room down to this limit, and block the uploads of the
  others until that user's session ends. To keep uploads away from other data, point `TMPDIR` at
  a disk of its own. A full disk gives the same message. Open does not check it: a study is small.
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
  the first page.
- **Icons** are the image files that actions name (`action.icon = "icons/run.svg"`, the
  path that Qt reads). The backend serves them. An SVG icon is drawn in the color of the
  text, so it follows the light and dark themes: only its shape counts, as with a Lucide or
  Material icon. PNG, JPEG, GIF, WebP, and ICO files show as they are.
- **No push from the server.** The page changes in response to the user's own actions, with two
  exceptions. A status bar message clears itself after its timeout. While
  [jobs](threads.md) run, the page asks every 300 ms for the
  changes from their results.

### Serve the app to other users

Read this section and the next three before other people use the app, on a network or behind a
reverse proxy: [How long sessions last](#how-long-sessions-last),
[Keep sessions on disk](#keep-sessions-on-disk), and
[What the server refuses](#what-the-server-refuses).

- **No login of its own.** The app has no users or passwords: anyone who reaches its address
  uses it. Before you give it an address that other people can reach, restrict the access in
  front of it, for example with a password in the reverse proxy (see
  [Deploy behind nginx](#deploy-behind-nginx)). To know who is logged in, let the proxy name
  the user (see [Know the user behind a login proxy](#know-the-user-behind-a-login-proxy)).
- **Single process only.** The sessions live in the memory of one server process. By default,
  a restart starts them all over. The server signs the session cookie with a key that it makes
  when it starts. So after a restart, each browser gets a new, empty session, and the work that
  its user did not save is lost. To keep the sessions, set `session_folder` (see
  [Keep sessions on disk](#keep-sessions-on-disk)).
- **The browser must keep cookies.** A cookie ties a browser to its session. A browser that
  refuses cookies, or whose cookies a proxy removes, gets a page that says that the app needs
  them, and no session. Let the proxy pass the `Cookie` and `Set-Cookie` headers on.

### How long sessions last

The server ends a session that nobody uses, and limits what the sessions take: their number, their
widgets, and their downloads.

- **A browser keeps its id longer than its sessions.** `MainView.browser_id` stays the same
  for `browser_ttl` after the browser's last visit (see
  [Show a browser its own work](#show-a-browser-its-own-work)).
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
  does not happen with [a session per tab](#a-session-per-tab).

### Keep sessions on disk

By default, the sessions are in memory only. On disk, idle sessions free their memory, and all of
them can survive a restart of the server.

- **Idle sessions can wait on disk.** Set `session_idle`, in seconds, for example
  `WebSettings(session_idle=300.0)`. The server then saves each session that is idle for that
  long to the system's temporary folder, and frees its memory. Its next request
  opens it again, and its page reloads on the same address: the action of that request is
  lost, and the user does it again. A link that downloads, such as a table's CSV or a chart's
  image, fails until the page reloads. The session keeps what a study keeps. It also keeps its
  study file, its language, the uploads of its path fields and upload views, the text of its
  consoles, and the `SESSION` fields (see
  [What a session keeps](saving-and-loading-state.md#what-a-session-keeps)). What a callback set
  and a study doesn't hold, such as a label's text, an image or a table's `cell_styles`, comes
  back only if the app gives it again on `loaded`, or on `session_restored` for what depends on
  the `SESSION` fields. Sessions on disk don't count in `max_sessions`. At most 10 000 are on
  disk (`max_saved_sessions`): past it, idle sessions stay in memory. A session on disk ends
  after `session_ttl` too, and the server removes the sessions on disk when it stops.
- **A session stays in memory while it holds what it can't save.** It stays while:
  - a job runs, or a request is in progress;
  - the page has a file of `MainView.download` to fetch, or a page of `open_url` to open;
  - a dialog is open;
  - a large table shows a source that the app gave other than on `loaded` or
    `session_restored`, for example from a file that the user chose (a source given on one of
    them comes back as the session wakes);
  - a console holds text, or an upload view holds a file, in a
    [list of views](../widgets/organizing-the-window.md#a-list-of-views);
  - `MainView.can_hibernate` returns False. Override it when a session holds something that its
    views' state and its model's data don't, for example an object that a callback built. A
    study saves neither the attributes of a view that are not fields nor the variables of a
    callback: a session that wakes doesn't have them.
- **A page that follows the other sessions doesn't keep its session.** A page whose model holds
  a [shared database](sqlite-model.md#a-database-shared-by-every-session) asks for the other
  sessions' writes every 2 seconds. These asks don't count as the user's requests: the session
  goes to disk after `session_idle`, and ends after `session_ttl`, as without them. While a job
  runs or a task repeats, the page asks as it does without a shared database, and these asks
  count. Once the session is gone, the page stops asking. It says so in a corner, in the app's
  language, with a link that reloads the page. To keep the session while its page is open,
  override `MainView.keeps_live`, for example for a board that the users watch without a
  click:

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
  [A main view with arguments](saving-and-loading-state.md#a-main-view-with-arguments)). One server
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

### What the server refuses

The server refuses the requests that could harm it, or that another site makes. Its headers also
tell the browser what the page may do. When users open the app at a name, set `allowed_hosts`.

- **Requests have a size limit.** The server refuses a request body larger than 6 MiB (413) before
  it reads it. A file upload's request can be `max_upload_size` plus 1 MiB, of any size on a
  server of one user (`--local`).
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
  from the app. It allows inline `style` attributes, which run no code.
- **Other headers.** Every response also sends `X-Content-Type-Options: nosniff`, so the
  browser keeps to the content type of each file, and `Referrer-Policy: same-origin`, so the
  addresses of the app are not sent to other sites.

### Change the server's limits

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

### A session per tab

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
  Another browser at the same address, such as a colleague's, gets a new session. So does
  another user (see [Know the user behind a login proxy](#know-the-user-behind-a-login-proxy)).
- **The browser must keep cookies.** A client that keeps none, such as a browser that refuses
  them or a script that checks the server, gets a page that says so. The server keeps no
  session for it.
- **Each tab holds its main view in memory** until its session ends, `session_ttl` after its
  last request, also once the user closed the tab. Each tab counts in `max_sessions`. Set
  `session_idle` to free the memory of the tabs left idle (see
  [Change the server's limits](#change-the-servers-limits)).
- **A closed tab's work stays at its address only.** The app's address opens a new session, not
  the session of a tab that the user closed. Until that session ends, the browser's history
  opens it again, and so does a bookmark of its address.
- **The tabs of a browser have the same `browser_id`.** Label with it the work of each browser,
  as without a session per tab (see [Show a browser its own work](#show-a-browser-its-own-work)).

Qt and Textual ignore the setting: each run of the app has one window.

### Change the look of the web app

The web app takes the colors and the font of the app's `theme` (see
[Give the app its own colors](#give-the-app-its-own-colors)), and the corners and the borders
too. Give the rest of its look to `run` as a `WebStyle`: its `stylesheets` add CSS rules of
your own, from a `folder` that holds them with their fonts and images. Qt and Textual ignore
the `WebStyle`.

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class StudioMainView(cui.MainView):
    pass


if __name__ == "__main__":
    cui.run(
        StudioMainView,
        theme=cui.Theme(
            light=cui.Palette(primary="#0b5cad", primary_content="#ffffff"),
            dark=cui.Palette(primary="#6ea8ff", primary_content="#0a1a2f"),
            radius_field="0.125rem",
            radius_box="0.25rem",
            font='"Inter", sans-serif',
        ),
        web_style=cui.WebStyle(folder=Path("style"), stylesheets=("studio.css",)),
    )
```

- **The theme.** The header's Theme menu still picks Light, Dark, or the browser's preference,
  and the charts take their colors from the theme. A theme for the web only goes in
  `WebStyle(theme=...)`, which Qt and Textual ignore. If you pass `theme` to `run`, leave
  the theme in `WebStyle` at its default. A customized theme in both places raises
  `ValueError`.
- **The stylesheets.** The page loads them after ComposeUI's stylesheet and the theme, in their
  order, so their rules win. The server serves `folder` at `/_composeui/style/files/`. A
  stylesheet names a font or an image of the folder by its relative path, such as
  `url("fonts/inter.woff2")` in an `@font-face` rule. The server serves no hidden file, no file
  outside the folder, and only stylesheets, fonts, and images.
- **The checks at start.** The page's policy blocks files from other addresses. So the server
  refuses to start when a stylesheet is missing, uses `@import`, or names in `url(...)` an
  address or a file that the folder doesn't serve. List each stylesheet in `stylesheets`
  instead of importing it. A stylesheet that you edit while the server runs shows at the next
  page load, and the server checks it again when it starts again.
- **The parts to select.** Select a part of the page by its `data-cui` attribute, such as
  `[data-cui="header"] { border-bottom-width: 4px; }`. ComposeUI keeps these attributes. Its
  classes and the rest of its markup are not part of the API.

These are the parts that carry a `data-cui`:

| `data-cui` | Part of the page |
| --- | --- |
| `header` | The header, with the brand, the pages' tabs, the toolbars, and the menus |
| `brand` | The app's icon and title, in the header |
| `page_tabs` | The tabs of the router's pages, in the header |
| `page_list` | The list of the router's pages, at the top of the sidebar, with `PageNavigation.SIDE_LIST` |
| `sidebar` | The sidebar |
| `content` | The page's column, under the header |
| `card` | The page's views, in the column, on the page itself: it has no box of its own |
| `status_line` | The line of the status bar and its zones, at the bottom, when the main view has a `StatusZones` |
| `row` | A form row, in a form or alone: its label, its field, and its message |
| The kind of widget | Each widget, such as `button`, `input`, `combobox`, `form`, `group_form`, `table`, `chart`, or `tabs` |

A button also has a `data-variant` that gives its `variant`: `primary`, `secondary`, or
`danger`. A frame of a `Tone` has a `data-cui-tone` that gives its tone, such as `error`, and a
frame with `card=True` has a `data-cui-card`.

A `WebApplication` or a `WebModelApplication` takes the style as `style=`. The API reference of
[`WebStyle`](../api/webstyle.md) describes each field.

### Deploy behind nginx

The app serves plain HTTP. To give other users the app over HTTPS, put it behind a reverse
proxy such as [nginx](https://nginx.org/), which holds the certificate. Run the app as one
process, on its default address `127.0.0.1:8000`, so that only the proxy reaches it. Allow the
name that the users open, as
[What the server refuses](#what-the-server-refuses) explains. Without it, the server
refuses every request that nginx sends (400):

```bash
COMPOSEUI_ALLOWED_HOSTS=app.example.org python app.py --backend web
```

If you do not trust all the users, also refuse the regular expressions of table filters:

```bash
COMPOSEUI_ALLOWED_HOSTS=app.example.org COMPOSEUI_FILTER_PATTERNS=off python app.py --backend web
```

Keep the process running with your service manager, for example a systemd service. In a
systemd service, set each variable with an `Environment=` line, such as
`Environment=COMPOSEUI_ALLOWED_HOSTS=app.example.org`. Then give nginx a `server` block such
as this one:

```nginx
server {
    listen 443 ssl;
    server_name app.example.org;
    ssl_certificate /etc/ssl/app.example.org.pem;
    ssl_certificate_key /etc/ssl/app.example.org.key;

    client_max_body_size 6m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        add_header Strict-Transport-Security "max-age=31536000" always;
    }
}
```

Each line keeps a part of the app working:

- **`proxy_set_header Host $http_host`** gives the app the address that the browser used,
  with its port. The app must allow its name, here `app.example.org`. Without this line, nginx
  sends `127.0.0.1:8000`, an address that the server always answers: it can then no longer
  refuse another site's name. With `$host`, the port is lost. In both cases, the server refuses
  the actions of a browser that sends only an `Origin` header (403), because the origin does
  not match the address that the app sees. Browsers send `Sec-Fetch-Site` only over HTTPS and
  to `localhost`, so on plain HTTP this applies to every action.
- **`proxy_set_header X-Forwarded-Proto $scheme`** tells the app that the browser used
  HTTPS. The server reads it only from the addresses in the `FORWARDED_ALLOW_IPS`
  environment variable, `127.0.0.1` by default. If nginx runs on another machine, set this
  variable to its address.
- **`client_max_body_size 6m`** lets a study or a file of up to 5 MiB through. nginx's own
  limit is 1 MiB: above it, nginx refuses Open and the file inputs (413) before the app
  sees the request. With a larger `max_upload_size`, set this limit to that size plus 1 MiB.
  Never start an app behind nginx with `--local`, which removes the app's own limit.
- **`Strict-Transport-Security`** makes the browser use HTTPS for the site from then on. The
  session cookie has no `Secure` flag, so serve the app over HTTPS only. Redirect plain
  HTTP to HTTPS in a `server` block of its own.

nginx passes the `Origin`, `Referer`, and `Sec-Fetch-*` headers on as the browser sent
them. Do not remove them: the server needs them to accept the app's own requests.

The app has no login. To ask for a password, add these lines to the `location` block:

```nginx
        auth_basic "Pipes";
        auth_basic_user_file /etc/nginx/app.htpasswd;
```

Then add a user to the file. `openssl` asks for the user's password:

```bash
printf "ada:%s\n" "$(openssl passwd -apr1)" >> /etc/nginx/app.htpasswd
```

nginx then asks for a user and a password before the first page, and the browser sends
them with each of the app's requests. Each user still gets their own session in each
browser. To tell the app which user is logged in, see
[Know the user behind a login proxy](#know-the-user-behind-a-login-proxy).

### Know the user behind a login proxy

The app can take the user from a login proxy in front of it. The proxy logs the user in, with
a password, OIDC or SAML2, and names the user in a header of each request. Set the header's
name in `user_header`. Many proxies also give the user's name and email in headers of their own:
set those names in `user_name_header` and `user_email_header`. Read the user in `MainView.user`,
a `User`, for example to label the records that each user writes with `user.id`, or to greet
them by their name:

```python
import composeui as cui


@cui.define_view
class GreetingView(cui.MainView):
    hello: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        if self.user is None:
            self.hello.text = "Hello"
        else:
            self.hello.text = f"Hello, {self.user.name or self.user.id}"


if __name__ == "__main__":
    cui.run(
        GreetingView,
        web_settings=cui.WebSettings(
            user_header="Remote-User",
            user_name_header="Remote-Name",
            user_email_header="Remote-Email",
        ),
    )
```

A `User` has three attributes:

- **`id`**: the user, as `user_header` names them, such as a login name or an email address.
  Only the id tells users apart.
- **`name`**: the user's name for display, from `user_name_header`, or None.
- **`email`**: the user's email address, from `user_email_header`, or None.

Never grant access by `name` or `email`. A user can often change both at the identity provider,
and the provider may not have checked the email. Use `id`. To keep a list of the app's users in
a database, see [Record the app's users](sqlite-model.md#record-the-apps-users).

With `user_header`, the server works as follows:

- **Each request names its user.** The server answers 403 to a request without the header, with
  an empty one, with two of them, or with a name that isn't UTF-8. A missing line in the
  proxy's configuration shows at the first page.
- **The name and the email can be missing.** A request without the name's or the email's
  header, or with an empty value, or with one that isn't UTF-8, gives None. A request with two
  of one of these headers gets 403, as for two users.
- **Each user gets their own sessions.** A session belongs to the user that it was made for.
  When another user logs in to the same browser, that user gets a new session, and the page of
  the previous user's session reloads. A session saved to disk (`session_idle`,
  `session_folder`, `--reload`) opens for its own user only. A server without `user_header`
  opens none of the sessions that users saved.
- **Each user of a browser gets their own `browser_id`.** Two users of one browser don't see
  each other's work (see [Show a browser its own work](#show-a-browser-its-own-work)).
- **`user` never changes for a main view.** It is known once the main view is made. A session
  that was saved to disk gets the name and the email of the request that opens it again.
  Without `user_header`, and on Qt and Textual, it is None.

The server can't tell the proxy's requests from others. Anyone who reaches the server
another way can name any user in the header. So:

- **Only the proxy may reach the server.** Keep the server on its default address
  `127.0.0.1`, behind a proxy on the same machine, or on a network that only the proxy reaches.
- **The proxy sets the headers on each request.** It must replace a header of each name that the
  browser sent, the name's and the email's too. nginx's `proxy_set_header` does.

With the Basic Auth of [Deploy behind nginx](#deploy-behind-nginx), add this line to the
`location` block. nginx then sends the name that the user typed:

```nginx
        proxy_set_header Remote-User $remote_user;
```

For OIDC, such as Keycloak, Microsoft Entra ID or Google, put
[OAuth2 Proxy](https://oauth2-proxy.github.io/oauth2-proxy/) beside nginx. nginx asks OAuth2
Proxy whether each request is logged in (`auth_request`), and sends the user that it answers.
This recipe follows OAuth2 Proxy's guide for nginx, and has not been tried with ComposeUI yet.
Start OAuth2 Proxy with the client that the identity provider gave the app, with
`--reverse-proxy` and `--set-xauthrequest`, then add these blocks to the `server` block:

```nginx
    location /oauth2/ {
        proxy_pass http://127.0.0.1:4180;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Auth-Request-Redirect $request_uri;
    }

    location = /oauth2/auth {
        proxy_pass http://127.0.0.1:4180;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Content-Length "";
        proxy_pass_request_body off;
    }

    location @oauth2_signin {
        return 302 /oauth2/sign_in?rd=$scheme://$host$request_uri;
    }
```

In the app's `location /` block, add:

```nginx
        auth_request /oauth2/auth;
        error_page 401 = @oauth2_signin;
        auth_request_set $user $upstream_http_x_auth_request_user;
        auth_request_set $email $upstream_http_x_auth_request_email;
        proxy_set_header Remote-User $user;
        proxy_set_header Remote-Email $email;
```

Set `user_email_header="Remote-Email"` to read the email. OAuth2 Proxy gives no name for
display.

The user is the provider's id of the user. With `--prefer-email-to-user`, OAuth2 Proxy gives
the user's email instead. Its address `/oauth2/sign_out` logs the user out of OAuth2 Proxy,
not of the identity provider: set it in `logout_url` (see
[Log the user out](#log-the-user-out)).

### Log the user out

Set the login proxy's logout address in `logout_url`. The page then shows the user at the right
of its header: a menu, named by the user's name or else their id, with their email and a
**Log out** entry. Log out sends the page to the proxy's address, and the proxy logs the user
out:

```python
import composeui as cui


@cui.define_view
class GreetingView(cui.MainView):
    hello: cui.LabelView = cui.child(cui.LabelView, text="Hello")


if __name__ == "__main__":
    cui.run(
        GreetingView,
        web_settings=cui.WebSettings(
            user_header="Remote-User",
            user_email_header="Remote-Email",
            logout_url="/oauth2/sign_out",
        ),
    )
```

`logout_url` is a path of the server, such as `"/oauth2/sign_out"`, or an `http` or `https`
URL. It needs `user_header`. Log out works as follows:

- **The session stays.** Log out works as closing the tab does: when the same user logs in
  again before the session ends (`session_ttl`), they find the app as they left it. Another
  user who logs in gets a session of their own.
- **The app decides what Log out does.** Log out calls `MainView.on_log_out`, which calls
  `MainView.log_out`. Override `on_log_out` to ask first, or to end the session too. Call
  `log_out` when the user can leave. If it is never called, the user stays in the app.
- **The page leaves with the next answer.** After `log_out`, the session's next answer sends
  the page to `logout_url`: the answer of the click on Log out, of a dialog's answer, of the
  poll that brings a job's result, or of the page's load. Without `logout_url`, and on Qt and
  Textual, `log_out` does nothing.
- **One Log out at a time.** While a job that `on_log_out` started runs, another click on Log
  out does nothing. Once the app called `log_out`, a click on Log out leaves without calling
  `on_log_out` again. Else a second job's `log_out` would send the user back to the proxy once
  they log in again. Only the jobs that `on_log_out` starts count: start such a job there, not in
  a dialog's answer.

For example, this main view asks before Log out, and ends the session once the user agrees:

```python
import composeui as cui


@cui.define_view
class AppView(cui.MainView):
    confirm_log_out: cui.DialogView = cui.child(
        cui.DialogView, title="Log out?", text="Your work here ends.", kind=cui.DialogKind.CONFIRM
    )

    def on_log_out(self) -> None:
        self.confirm_log_out.ask(self.end_and_log_out)

    def end_and_log_out(self) -> None:
        self.close()  # ends the session, as Exit does
        self.log_out()
```

To warn about unsaved changes instead, call `self.ask_discard_changes(proceed=self.log_out)`
in `on_log_out` (see [Unsaved changes](saving-and-loading-state.md#unsaved-changes)). This also asks
about the run of a task built with `asks_before_close`. As `log_out` leaves the jobs running, call
`self.jobs.drop()` before it in `proceed`.
