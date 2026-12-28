# Reloading on a change

With `--reload`, a change to a watched Python file triggers a reload. Qt and Textual use
`composeui.core.reload`. The web uses uvicorn's reload. The user guide explains
[what the user sees](../user-guide/running-the-app.md#reloading-the-app-on-a-change).

Each backend runs the program again from `__main__`. So `composeui run` (`composeui/cli.py`) gives
the file's `__main__` the module spec of `composeui.cli`. It keeps the file's path in the
`COMPOSEUI_APP_FILE` environment variable. To run the file again, `composeui.cli` reads the
variable.

## Reloading on Qt

The diagram shows the two reload paths when the Qt app takes the request and saves the
[study](../user-guide/core-concepts.md#studies).

![Qt saves the study before it reloads in place or restarts.](../images/qt-reload.svg)

On Qt, `--reload` works like this:

1. **A supervisor process.** With `--reload`, the process that the user starts runs
   `run_reloading` and shows no window. It runs the same command line again in a child
   process (`program_command`). The `COMPOSEUI_RELOADED` environment variable marks the
   child, so the child shows the app and does not start a supervisor of its own. The
   variable holds a scratch directory that the two processes share.
2. **Watching the files.** `watch_changes` watches the Python files under the current
   directory. It skips hidden directories, `__pycache__`, `node_modules`, and
   `site-packages`. With watchfiles, the system reports the changes
   (`force_polling=False`). Without watchfiles, and for a Windows drive under WSL
   (`has_change_events`), the supervisor compares the modification times every half
   second. watchfiles polls everywhere on WSL by default, and its polling misses changes.
3. **The start.** Just before its event loop starts, and so before any user input, the app
   makes the `following` file of the scratch directory (`start_following`). A change that comes
   before that file exists cannot reach the app yet. So the supervisor makes the file itself,
   and starts a new child at once (step 6). Each process makes the file only if it is missing
   (`O_EXCL`), so only one of them wins. An app that finds the file already made exits without
   saving: the study of the previous run is still the one to open. The supervisor removes the
   file before it starts each child.
4. **The change request.** On a change, the supervisor writes the paths of the changed files
   to the `changes` file of the scratch directory. Once its event loop runs, the app looks for
   it every 200 ms, reads it, and takes the request by renaming it to `taken` (`take_changes`).
   Once the app takes the request, the supervisor waits without a timeout. So the app
   reads the list first: it can't take a request that it couldn't read. The timer can take
   the request in a dialog's nested event loop. The callback returns without reloading while
   that loop runs. Back in the main event loop, the app saves the study to the same directory
   (`save_reloaded_state`): the view state, the model's data, and in `session.json` the
   study file's path and its time as opened or saved, the file that Open left values out of,
   whether the study has unsaved changes, the language shown, the `SESSION` fields (where the
   user is, and what the app shows), and the state and the `SESSION` fields of a new main view
   of this code.
   `load_reloaded_state` compares that state with a new main view of the changed code. A
   field that differs takes the value of the changed code (`_with_code_edits`), and so does a
   `SESSION` field of what the app shows (`_without_code_edits`). Both views
   come from the class, so that a build function cannot make them differ without an edit.
5. **In place.** When only the app's own code changed (`can_reload_in_place`),
   `rerun_program` removes the program's modules from `sys.modules`. These are the modules
   under the current directory, without ComposeUI's. Then it runs the program again as a new
   `__main__`. This run reads no compiled code, which can be the previous code's after an edit
   within the same second, and writes none. The app's `run` calls `keep_rerun`, which keeps the
   new app and ends the program there, as `run` would.
   If the theme stays the same, `_Reloads` opens the study in
   the new main view. It detaches the previous views from their widgets (`_forget_widgets`), then
   renders the new main view into the same `QMainWindow` (`QtMainRenderer(view, window)` removes the
   previous bars, menus, and sidebar). Then the app removes the `taken` file
   (`acknowledge_changes`), and the supervisor keeps it running.
   Before `_Reloads` touches the window, it loads the renderers of the new main view's views
   (`_check_renderers`): the program doesn't import the module that a view names with `qt`. An error
   there counts as an error of the program, unless the same renderer failed for the app shown too.
   The registry keeps what each view class gives, so `rerun_program` first forgets what the previous
   modules gave, and takes it back on an error.
6. **In a new process.** When the theme or ComposeUI's own code changes, the app exits after it
   saves the study. So does an app with [services](architecture.md#services), or one whose change
   adds or removes one: the new app's services would run beside the previous app's, which end
   only with it. It
   does the same when the new main view fails to show. It exits without the question on unsaved
   changes (`_quit_without_asking`). Qt 6's `QApplication.quit` closes the windows. If a window
   refuses to close, the app keeps running. The supervisor then starts a new child, which opens
   the study (`load_reloaded_state`). It does the same when the app does not take the request
   within 5 seconds, after it terminates it, and at once when the app has not made the `following`
   file yet. When the program fails while it runs again, for example on a syntax error, the app
   logs the error, keeps the previous code, and answers.

The supervisor stops its child when it exits, also on Ctrl+C or `kill` (SIGTERM).

**Files that another program holds.** On Windows, a program that has a file open, such as an
antivirus, can stop the others from reading, renaming, or removing it. When the app can't read or
rename the `changes` file, it looks again 200 ms later, and the 5 seconds still apply. The app and
the supervisor try their other renames and removals of these files again for 2 seconds
(`_once_free`). After that, the error is raised.

## Reloading on Textual

Textual has the supervisor and the change request of Qt, but not the reload in place: its app
saves the study and exits on every request, and the supervisor starts a new child. Its
timer starts once the Textual app is mounted (`mounted_callbacks`), where it also makes the
`following` file. The supervisor logs a change only after the app answered or exited, so it
never prints over a terminal app.

## Reloading on the web

The web's `--reload` is uvicorn's, which restarts the server process. The web app only tells
watchfiles not to poll where the system reports the changes. Its sessions outlive the
processes: the process that `run` starts makes a scratch directory and a key that signs
the session cookies, and gives both to the server's processes through environment
variables. Each process takes the key out of its environment before it runs the app's code, so that
the programs that the app starts don't inherit it. Each process saves its sessions as it stops, in
its lifespan's end (`SessionStore.save_all`, with `save_reloaded_state`). It drops each session's
jobs first: a job in a transaction would wait for the session, and the save for the job. The next
takes them as sessions on disk, and opens one when its cookie comes back, under the same id, as it
wakes an idle session (see [Sessions on disk](web-sessions.md#sessions-on-disk)). Its pages ask
`GET /_composeui/reload` every second, naming the process that served them (`reload_poller`):
another process answers with `HX-Refresh`.
