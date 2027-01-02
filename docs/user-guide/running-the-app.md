# Running the app

An app starts on one backend. In development, it reloads the changed code. Its log shows what it
does.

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

An installed package can add a backend, which `--backend` then takes too. See
[Add a backend from another package](../technical-guide/extending.md#add-a-backend-from-another-package).

`run` imports only the backend that you choose. Without the extra of that backend, `run`
stops, and says which extra to install, for example `pip install "composeui[web]"`. `run`
leaves the rest of the command line to the app (`--help` lists it). Every app takes `-f FILE`,
a [study](core-concepts.md#studies) to open at the start, and `--language`, the
language of its [texts](translation.md). `run(MainViewClass, services=[...])` starts the app's
[services](shared-by-sessions.md#services-of-the-app). To always start one backend,
build its application yourself, for example `QtApplication(build_main_view=HelloMainView).run()`.

Every application takes a function it can call without arguments to build the main view.
On the web, it calls the function for each new session. If the main view's constructor needs
arguments, pass a function that supplies them, as in
[A main view with arguments](saving-and-loading-state.md#a-main-view-with-arguments).

- **In development,** `--reload` runs the changed code each time that you save a Python
  file. See [Reloading the app on a change](#reloading-the-app-on-a-change).
- **On the web,** each browser gets its own session, and the server protects the pages from other
  sites. Read
  [Serve the app to other users](../deploying/serving-the-app.md#serve-the-app-to-other-users)
  before other people use the app.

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
[Serve the app to other users](../deploying/serving-the-app.md#serve-the-app-to-other-users).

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
[Open folders, files and pages for the user](users-computer-and-browser.md#open-folders-files-and-pages-for-the-user).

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

## Reloading the app on a change

Use `--reload` for development, on every backend: the app runs the changed code when a
Python file under the current folder changes. The web restarts its server (see
[The web backend](web-backend.md)). On Qt and Textual, the process that you start does not show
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
for example `uv run python -m examples.gallery --backend qt --reload`. With the `reload` extra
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

## More about running the app

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- <a id="the-user-s-computer-and-browser" name="the-user-s-computer-and-browser"></a>
  <a id="the-users-computer-and-browser" name="the-users-computer-and-browser"></a>
  [The user's computer and browser](users-computer-and-browser.md)
  - <a id="open-folders-files-and-pages-for-the-user" name="open-folders-files-and-pages-for-the-user"></a>
    [Open folders, files and pages for the user](users-computer-and-browser.md#open-folders-files-and-pages-for-the-user)
  - <a id="show-a-browser-its-own-work" name="show-a-browser-its-own-work"></a>
    [Show a browser its own work](users-computer-and-browser.md#show-a-browser-its-own-work)
  - <a id="show-times-in-the-user-s-time-zone" name="show-times-in-the-user-s-time-zone"></a>
    <a id="show-times-in-the-users-time-zone" name="show-times-in-the-users-time-zone"></a>
    [Show times in the user's time zone](users-computer-and-browser.md#show-times-in-the-users-time-zone)
- <a id="the-app-s-look" name="the-app-s-look"></a>
  <a id="the-apps-look" name="the-apps-look"></a>
  [The app's look](apps-look.md)
  - <a id="give-the-app-its-own-colors" name="give-the-app-its-own-colors"></a>
    [Give the app its own colors](apps-look.md#give-the-app-its-own-colors)
  - <a id="let-the-user-pick-light-or-dark" name="let-the-user-pick-light-or-dark"></a>
    [Let the user pick light or dark](apps-look.md#let-the-user-pick-light-or-dark)
  - <a id="change-the-look-of-the-qt-app" name="change-the-look-of-the-qt-app"></a>
    [Change the look of the Qt app](apps-look.md#change-the-look-of-the-qt-app)
  - <a id="change-the-look-of-the-web-app" name="change-the-look-of-the-web-app"></a>
    [Change the look of the web app](apps-look.md#change-the-look-of-the-web-app)
- <a id="web-backend" name="web-backend"></a>
  [The web backend](web-backend.md)
  - <a id="how-the-web-differs-from-a-window" name="how-the-web-differs-from-a-window"></a>
    [How the web differs from a window](web-backend.md#how-the-web-differs-from-a-window)
  - <a id="a-session-per-tab" name="a-session-per-tab"></a>
    [A session per tab](web-backend.md#a-session-per-tab)
- [Serving the app to other users](../deploying/serving-the-app.md)
  - <a id="serve-the-app-to-other-users" name="serve-the-app-to-other-users"></a>
    [Serve the app to other users](../deploying/serving-the-app.md#serve-the-app-to-other-users)
  - <a id="how-long-sessions-last" name="how-long-sessions-last"></a>
    [How long sessions last](../deploying/serving-the-app.md#how-long-sessions-last)
  - <a id="keep-sessions-on-disk" name="keep-sessions-on-disk"></a>
    [Keep sessions on disk](../deploying/serving-the-app.md#keep-sessions-on-disk)
  - <a id="what-the-server-refuses" name="what-the-server-refuses"></a>
    [What the server refuses](../deploying/serving-the-app.md#what-the-server-refuses)
  - <a id="change-the-server-s-limits" name="change-the-server-s-limits"></a>
    <a id="change-the-servers-limits" name="change-the-servers-limits"></a>
    [Change the server's limits](../deploying/serving-the-app.md#change-the-servers-limits)
- [Deploying behind a proxy](../deploying/deploying-behind-a-proxy.md)
  - <a id="deploy-behind-nginx" name="deploy-behind-nginx"></a>
    [Deploy behind nginx](../deploying/deploying-behind-a-proxy.md#deploy-behind-nginx)
  - <a id="know-the-user-behind-a-login-proxy" name="know-the-user-behind-a-login-proxy"></a>
    [Know the user behind a login proxy](../deploying/deploying-behind-a-proxy.md#know-the-user-behind-a-login-proxy)
  - <a id="log-the-user-out" name="log-the-user-out"></a>
    [Log the user out](../deploying/deploying-behind-a-proxy.md#log-the-user-out)
