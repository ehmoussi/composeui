# The main view

A subclass of `MainView` is the app. Its class variables configure it:

- **`app_title`** is the name of the app, in the title of the window. What the app
  does now can show before it (see [The app's status](#the-apps-status)).
- **`extension`** is the file type of its studies, for example `".pipe"`.
- **`has_file_menu = False`** leaves out the File menu, for an app without studies (see
  [The File menu and picking a file](#the-file-menu-and-picking-a-file)).
- **`app_icon`** is the icon of the app (see [The app's icon](#the-apps-icon)).
- **`qt`** is the size of the window on Qt (see [The window's size](#the-windows-size)).
- **`web`** is the width of the content on the web, and its card, also in an app without pages
  (see [Page width](../widgets/organizing-the-window.md#page-width)).
- **`translations_dir`** is the folder of its catalogs (see
  [Translating the app](translation.md)).

Its view fields are the content of the window, one above the other. Its `status_bar` shows
short messages, its `notification` an error until the user closes it, and its `jobs`
[run work in threads](threads.md).

A dashboard's main view, `DashboardView`, is wide and has no File menu: see
[Dashboards from a dataframe](dashboards.md#a-dashboards-main-view).

## The status bar

The `status_bar` of the main view, a `StatusBar`, is a line at the bottom of the window. It shows
a short message to the user, for example "Saved":

```python
main_view.status_bar.show_message("Saved")
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The web status bar shows Saved](../images/guide/status-web.png) | ![Saved appears at the bottom of the window](../images/guide/status-qt.png) | ![The terminal status bar shows Saved](../images/guide/status-textual.png) |

- **The message goes after `timeout` seconds,** 3 by default. With a `timeout` of 0, it
  stays until the next message, or until `clear_message()`.
- **A new message replaces the previous one,** and its timeout starts again.
- **`message`** holds the message shown, or `""`. It is not part of a study: New and Open
  clear the message shown, and an autosave restored, a web session woken from disk, or a
  reload starts with no message. Show a message about the study opened from a callback of
  `loaded` (see
  [React to New, Open and a restore](saving-and-loading-state.md#react-to-new-open-and-a-restore)):
  it runs after each New, Open and restore. A [reactive method](reactive-methods.md) shows its
  message only when a value that it reads changes with the study.

ComposeUI writes in the status bar too, for example when a file is saved or a table is
exported. It shows a failure in a [notification](#notifications). Qt shows a `QStatusBar`,
Textual a line at the bottom of the screen, and the web a footer at the bottom of the page. On
the web, the page clears the message itself after its timeout.

## Status bar zones

A zone is a view that stays in the status bar, on the right of the message: the state of the app,
the date of the last run, or the progress of a computation. The view fields of a `StatusZones`
are the zones, in the order of the fields. Make it a field of the main view, as a
[`ToolBar`](../widgets/menus-and-toolbars.md#toolbars):

```python
import composeui as cui


@cui.define_view
class RunZones(cui.StatusZones):
    state: cui.LabelView = cui.child(cui.LabelView, text="● Ready", role=cui.TextRole.SUCCESS)
    last_run: cui.LabelView = cui.child(cui.LabelView, text="No run yet", role=cui.TextRole.MUTED)
    progress: cui.ProgressBarView = cui.child(cui.ProgressBarView)


@cui.define_view
class RunView(cui.MainView):
    zones: RunZones = cui.child(RunZones)


main_view = RunView()
main_view.zones.last_run.text = "Last run: 12:03"
main_view.zones.progress.value = 40
main_view.status_bar.show_message("Saved")  # the zones stay shown
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The web status bar shows Saved on the left, and a state, a date and a progress bar on the right](../images/guide/status-zones-web.png) | ![The status bar shows Saved on the left, and a state, a date and a progress bar on the right](../images/guide/status-zones-qt.png) | ![The terminal status bar shows Saved, then a state, a date and a progress bar](../images/guide/status-zones-textual.png) |

- **The views to use.** The bar is one line: use a `LabelView` or a `ProgressBarView`. The
  `role` of a label gives its color. Set `is_visible` to `False` to hide a zone, such as the
  progress bar between two runs.
- **A zone is not part of a study.** It shows what the app does now: a change of a zone is not an
  unsaved change, and New and Open leave the zones as they are. An autosave restored starts with
  the zones as the code builds them. A reload and a web session woken from disk too, except a
  zone's progress bar, which the session keeps. To show a
  zone about the study opened, set it in a callback of `loaded`
  (see
  [React to New, Open and a restore](saving-and-loading-state.md#react-to-new-open-and-a-restore)).
- **A value that changes on its own,** such as the memory used or the duration of a run: measure it
  in a task that [repeats](tasks.md#repeat-a-task), and set the zone in its `finished` callback.
  The web also shows the change then.
- **On a narrow screen,** the web moves the zones to a second line when they don't fit beside the
  message. Textual keeps the bar on one line: it cuts a long message, then the last zones.

On the web, a screen reader reads out each message, but not the changes of the zones.

## Notifications

`notify` shows a message above the page, with its severity, a `LogType`, in the main view's
`notification`, a `NotificationBar`. Use it for a message that the user must not miss, such as
why a file can't be saved:

```python
import composeui as cui

main_view.notify("Can't save to study.pipe: the disk is full.", cui.LogType.ERROR)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![An error notification says the disk is full](../images/guide/notification-web.png) | ![An error notification says the disk is full, on Qt](../images/guide/notification-qt.png) | ![An error notification says the disk is full, in a terminal](../images/guide/notification-textual.png) |

- **A warning or an error stays** until the user closes it, the next message replaces it, or
  the app calls `main_view.clear_notification()`.
- **An information goes after `timeout` seconds,** 5 by default (`notification.timeout`). Its
  kind is `LogType.INFO`, the default of `notify`. With a `timeout` of 0, it stays too.
- **One message at a time.** A new message replaces the previous one. The same message again
  starts its timeout again.
- **The user closes it** with the button at its end. Then `notification.closed` emits. It never
  emits when the app clears the message.
- **`notification.message` and `notification.kind`** hold the message shown, or `""`, and its
  kind.
- **Not study data.** A study never saves the notification. New and Open keep it, except the warning
  of the values that Open left out (see
  [Versions of the state](saving-and-loading-state.md#versions-of-the-state)), which they clear, and
  so does a Save into the file that Open left them out of. A notification doesn't count as an
  [unsaved change](saving-and-loading-state.md#unsaved-changes). A web session saved to disk while
  idle, and a [reload](running-the-app.md#reloading-the-app-on-a-change) after a change of the code,
  show none, except a warning of the values that they leave out.

ComposeUI shows its own failures and warnings this way, for example when a study fails to open or
leaves values out, a table refuses an edit, or the model refuses a change (`refusing`). Open's
warning comes after `loaded`, so it replaces a message that a callback of `loaded` shows. Qt shows a
tinted line with an icon of its kind above the pages, Textual a bordered line above the content,
outside its scrolling, and the web an alert above the page's views, kept in view below the header as
the page scrolls. The web reads an error or a warning out at once to a screen reader, and an
information when the reader is idle.
[`src/examples/heatsink/monitor.py`](../../src/examples/heatsink/monitor.py) says in a notification
why the case's input file can't be read.

## System notifications

`notify_system` shows a message as `notify` does. When the app's window or tab isn't the one in
front, the system also shows it. Use it for what the user waits for in another window, such as
the end of a long run:

```python
import composeui as cui

main_view.notify_system("Run 12 failed: no licence left.", cui.LogType.ERROR, title="Runs")
```

- **The bar shows it too,** with the rules of `notify`. The user sees it on coming back.
- **The title** is the app's title (`main_view.title`) when `title` is empty.
- **The same message again goes to the system again,** for example when a second run ends with
  the same text.
- **`main_view.system_notifications`** says whether the system shows them, a
  `NotificationPermission`: `GRANTED`, `DENIED`, `ASK` or `UNAVAILABLE`. Qt knows it once the
  window is made, the web once the page has loaded. Until then, and on Textual, it is
  `UNAVAILABLE`.

Qt shows the message in the system's notification area, with an icon of its kind. The icon stays
in the area until the app is in front again. A click on the message brings the window back, when
the desktop reports the click. The taskbar also shows that the window wants the user. A desktop
without a notification area, such as GNOME without an extension, shows only that:
`system_notifications` is then `UNAVAILABLE`.
Textual rings the terminal's bell when the terminal reports that it doesn't have the focus.

The web shows the browser's notification once the user allows it. A browser can refuse to ask
without a recent click, so ask from a button's callback with `ask_system_notifications`. The page
reports the permission as it loads and after the user's answer, each time with
`notification.permission_changed`. A change in the browser's settings shows at the page's next
load:

```python
import composeui as cui


@cui.define_view
class RunsMainView(cui.MainView):
    app_title = "Runs"

    allow: cui.ButtonView = cui.child(cui.ButtonView, text="Allow notifications", is_visible=False)


def build_main_view() -> RunsMainView:
    main_view = RunsMainView()
    main_view.allow.clicked.connect(main_view.ask_system_notifications)

    def show_allow(permission: cui.NotificationPermission) -> None:
        main_view.allow.is_visible = permission == cui.NotificationPermission.ASK

    main_view.notification.permission_changed.connect(show_allow)
    return main_view
```

A page served over plain HTTP, except on `localhost`, has no notifications: the browser gives them
only to a secure page. `system_notifications` is then `UNAVAILABLE`. A background tab gets the
message from the jobs' poller, which the browser can slow down to once a minute. When several
system messages come between two polls, the tab shows only the last one.

## The app's status

The `app_status` of the main view says what the app does now, before its name, in the title of the
browser's tab or of the window. The user reads it while the tab or the window is behind
another, for example during a long computation:

```python
import composeui as cui


@cui.define_view
class SolverMainView(cui.MainView):
    app_title = "Solver"


main_view = SolverMainView()
main_view.app_status = "45 %"  # the title is now "45 % – Solver"
```

- **Change it at any time.** Set it, for example, in a callback of a [task](tasks.md). With an empty
  text, the default, the title is the app's name alone. `app_title` is a class variable: code can't
  change the app's name while the app runs.
- **In a background tab,** the browser can slow down the page's requests to once a minute. The
  title is then late by as much.
- **In the title only.** The header of the page on the web, the name of a study's file and the
  [system notifications](#system-notifications) keep the app's name. To show a text in the window,
  use the [status bar](#the-status-bar).
- **Not study data.** A study doesn't save it. Open keeps it, and New clears it. A session keeps it
  (see [What a session keeps](saving-and-loading-state.md#what-a-session-keeps)).

Qt shows it in the title of the window, and the web in the title of the browser's tab. Textual
doesn't show it: a terminal shows no title of the app.

## The app's icon

A `MainView` shows its `app_icon`, an image file, as the app's icon. The default is
ComposeUI's icon. Set your own in the subclass, or set `None` for no icon:

```python
from pathlib import Path

import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = "Pipe Form"
    app_icon = Path(__file__).parent / "images" / "pipe.svg"
```

- **Qt** shows it as the window's icon.
- **The web** shows it in the browser tab and in the page's header, before the title.
  Without an icon, the header shows the first letter of the title in a badge.
- **Textual** shows no icon.

![The default ComposeUI icon appears beside the title in the browser header](../images/widgets/MainView-web.png)

## The window's size

On Qt, the app's `qt`, a `QtWindow`, gives the size of its window when it opens, and the least size
that the user can give to it. Each size is a width and a height, in pixels:

```python
import composeui as cui


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = "Pipe Form"
    qt = cui.QtWindow(size=(1200, 800), minimum_size=(720, 480))
```

- **Without a `size`,** the window opens at the size that its content asks for.
- **Without a `minimum_size`,** the least size is 720 × 480. A `size` below the least size is an
  error: give a smaller `minimum_size` too.
- **On a smaller screen,** the window opens within the screen.
- **With `--reload`,** the window keeps the size that the user gave to it.

`qt` changes nothing on the other backends: the browser and the terminal set the size of their own
window.

## Command-line options of your own

A `MainView` adds command-line options with its `add_arguments` classmethod. It gets their
values in `apply_arguments`, once it is wired. On the web, this happens for every session.

```python
import argparse
from pathlib import Path

import composeui as cui


@cui.define_view
class MarkdownMainView(cui.MainView):
    document: cui.MarkdownView = cui.child(cui.MarkdownView, text="Give a file with --markdown.")

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--markdown", type=Path, metavar="FILE", help="Show the Markdown FILE.")

    def apply_arguments(self, args: argparse.Namespace) -> None:
        if args.markdown is not None:
            self.document.text = args.markdown.read_text(encoding="utf-8")
```

[`src/examples/dataexplorer.py`](../../src/examples/dataexplorer.py) adds `--engine`, and
[`src/examples/heatsink/monitor.py`](../../src/examples/heatsink/monitor.py) adds `--case`.

## The File menu and picking a file

The standard File menu (`FileMenu`) provides study commands:

- **Qt and Textual:** New, Open, Save, Save As, and Exit. Save writes into the study's file.
  Save As asks for a file.
- **The web:** New, Open, and Save in the page header. Open uploads a study. Save downloads
  it instead of writing into the original file. There is no Save As or Exit.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The page header holds New, Open, and Save buttons](../images/widgets/FileMenu-web.png) | ![The File menu lists New, Open, Save, Save As, and Exit](../images/widgets/FileMenu-qt.png) | ![The footer lists the File menu keyboard shortcuts](../images/widgets/FileMenu-textual.png) |

See [Saving and loading state](saving-and-loading-state.md) and
[Unsaved changes](saving-and-loading-state.md#unsaved-changes). To leave out the File menu, set
`has_file_menu = False` on the `MainView`.

A `PickFileAction` is a menu or toolbar action that picks a file for the app to read (not a
study). `extensions` names the types that it offers, for example
`{"Markdown": (".md",)}`. `file_picked` emits the path of the file. On the web, the browser
uploads the file. The path is then a copy, which is deleted once the callbacks have run.

[`src/examples/heatsink/results.py`](../../src/examples/heatsink/results.py) has no File menu. It
opens the user's VTU files with a [file upload](../widgets/file-upload.md) instead of a
`PickFileAction`.
