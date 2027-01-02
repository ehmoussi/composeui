---
name: composeui
description: "Use when writing or changing an app built with ComposeUI, the Python MVVM layer whose views are typed attrs classes that a Qt, Textual, or web renderer shows: when the code imports composeui, defines a MainView, a FormView, or another view with @define_view, connects a Signal, or starts an app with run(); also when choosing widgets for a screen, or judging whether ComposeUI supports a feature. Holds the rules that keep such an app correct on every backend, a minimal app, and where the documentation is."
metadata:
  composeui-version: "0.7"
---

# ComposeUI

ComposeUI is a small MVVM layer. The app is a tree of views under a `MainView`. A view is a
typed `attrs` class that holds the state of a part of the UI. A renderer of the chosen
backend (Qt, Textual, or the web) binds each view to a widget. Signals carry events between
the views, the model, and the app. The API is early-stage and still moving: when the
documentation and this skill disagree, trust the documentation.

Full documentation: https://ehmoussi.github.io/composeui/ (an index for models is at
https://ehmoussi.github.io/composeui/llms.txt).

This file is a copy, for ComposeUI 0.7. The current skill is at
https://ehmoussi.github.io/composeui/skills/composeui/SKILL.md, published with the
documentation of the `main` branch. `python -c "import composeui; print(composeui.__version__)"`
gives the installed version. When it is newer than 0.7 (its first two numbers), or a name of
this file is not in the installed `composeui`, the copy is older than the code: read the
current skill, and tell the user to download it again.

To upgrade an app to a newer ComposeUI, read the changelog,
https://github.com/ehmoussi/composeui/blob/main/CHANGELOG.md. Read the section of each
release after the app's version, and change the app for each name that was renamed or removed.
Before 1.0, a minor version can break the API.

When the app needs a name that no release has yet, depend on a commit of `main`:
`"composeui[web] @ git+https://github.com/ehmoussi/composeui@<commit>"` in
`[project] dependencies`, which both pip and uv install. `uv add` with a git URL writes
`[tool.uv.sources]` instead, which pip ignores. Check that the name is in that commit, and
install the app with pip and with uv, not only in the current environment.

An installed commit has a version with `.dev`, such as `0.7.1.dev4+g1a2b3c4`. Its first two
numbers can be those of this copy, but the commit can have names that this copy does not
know. Then read the skill of that commit, at
https://raw.githubusercontent.com/ehmoussi/composeui/<commit>/docs/_site/skills/composeui/SKILL.md,
and download it again each time that the app moves to a new commit.

## A minimal app

```python
import composeui as cui


@cui.define_view
class GreetingInputView(cui.InputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.placeholder = "Type your name..."
        self.text_edited.connect(self._on_name_changed)

    def _on_name_changed(self, text: str, *, main_view: cui.MainView) -> None:
        main_view.status_bar.show_message(f"Hello, {text}!" if text else "")


@cui.define_view
class HelloMainView(cui.MainView):
    app_title = "Hello ComposeUI"
    extension = ".hello"

    greeting: GreetingInputView = cui.child(GreetingInputView)


if __name__ == "__main__":
    cui.run(HelloMainView)
```

Run it with `composeui run app.py`, which reloads on a change, or with `python app.py`. The web
(extra `web`) is the default. After the file, add `--backend qt` (extra `pyside6`) or
`--backend textual` (extra `tui`).

With `composeui run`, a file that defines one `MainView` class needs no `run` call. A file with a
model calls `run(HelloMainView, build_model=...)`. The web server's limits, such as how long an
idle session lives, go to `run(..., web_settings=WebSettings(...))`, from
`composeui.core.application`: not to class variables of a `WebApplication` subclass. A web app
that users open at a name other than `localhost` or an IP address, such as behind a reverse
proxy, allows it with `WebSettings(allowed_hosts=("app.example.org",))` or the
`COMPOSEUI_ALLOWED_HOSTS` environment variable: the server refuses other names (400). The app's
colors and font, on every backend, go to `run(..., theme=Theme(...))`, from
`composeui.core.theme`. The web page's stylesheets go to `run(..., web_style=WebStyle(...))`,
from `composeui.core.webstyle`, and the Qt app's to `run(..., qt_style=QtStyle(...))`, from
`composeui.core.qtstyle`. A web stylesheet selects the page's parts by their `data-cui`
attribute, never by ComposeUI's classes. A Qt stylesheet selects the widgets by their Qt class,
such as `QPushButton`.

For a web widget that ComposeUI lacks, draw a view with a script:
`define_view(renderer_key="my_app.dial", web=WebWidget(folder=..., script="dial.js"))`, from
`composeui.core.webwidget`. The key needs a dot. Mark each field that the script changes with
`metadata={JS_TWO_WAY: True}`, and give it its `<name>_changed` signal. For a click, mark a signal
with `metadata={JS_EVENT: True}`: the script calls `view.emit(name, value)`. Qt and Textual show the
ComposeUI view that the class subclasses, such as `SliderView`, or `FormSliderView` for a form row.
They don't show a direct subclass of `View` or `FormRowView`: check `renders(DialView)`. For a Qt or
Textual widget of the app's own, name its renderer class:
`define_view(..., qt="my_app.qt_widgets:QtDial", textual="my_app.textual_widgets:TextualDial")` (see
[Extend ComposeUI](https://ehmoussi.github.io/composeui/technical-guide/extending.html)). A view
with a script can hold views of ComposeUI in its fields, such as a chart in a card that the user
moves. The script places `view.views.<field>`, an element with the view drawn in it: move it, never
copy it or change what is in it. Subclass `VerticalView`, so that Qt and Textual show the views one
above the other.
The page refuses other sites, `eval` and WebAssembly by default: copy libraries into the folder. If
the script can't do without, give `WebWidget(needs=PageNeeds(images_from=[...]))`, and the same in
`WebSettings(page_needs=...)`. Ask the user before you add a need there. To draw the cells of a
`RecordTableView` with a script, such as a small curve, write
`Column("history", "Last day", text=last_value, web=WebCell("my_app.line", ...))`, where `WebCell`
takes the `folder` and `script` of a `WebWidget`. The script exports `mount(element, cell)` and
reads `cell.value` (JSON) and `cell.text`. The column can't have a `widget`. With `editable=True`,
the script calls `cell.set(value)`, and `mount` returns `{update(cell, changed)}` to show what the
app changes. An `editable` column can't have a `text`. In another column, the script only shows the
cell: no `update`, no `set`. Qt and Textual show the cell as text, where the user types the value
of an `editable` column. For a library with a dark theme, read `view.is_dark` or `cell.is_dark`.
When the page changes theme, a view's `update` gets `"is_dark"` in `changed`, as an editable cell's
does, and the other cells are mounted again.

## Find what ComposeUI already has

Look before you design a screen, and before you tell the user that ComposeUI lacks a
feature. An app often builds by hand what a view already does, such as a navigation that
`Router` and `PageView` give.

1. **Know the version.** Check the installed version, or the commit that the app pins (see
   above). Answer for that version.
2. **Search the public names.** The public API is the `__all__` of each module of `composeui.core`
   except `backend`, which ComposeUI's backends share. `composeui` holds the names of the modules
   that apps use: `python -c "import composeui; print(composeui.__all__)"`. Read the docstring and
   the signature of a candidate with `help(...)`. A name outside `__all__` can change in any
   release.
3. **Read the documentation of the need.** The widget catalog lists each view and its
   backends, with a link to the section that explains it. The user guide has a section per
   other feature, and the examples guide has complete apps. The site documents `main`: for an
   older release, trust the installed docstrings.
4. **Try a minimal example** of the candidate on the backends that the app uses, before you
   build around it or write a workaround. Run each code example before you answer with it.

When you assess a need, say which case it is:

- **Supported directly:** a view, a field, or a signal does it.
- **Supported by composition:** existing views do it together, such as a `ListView` whose
  rows are each a `HorizontalView` of labels and buttons.
- **Needs a new widget:** a view of the app, with a script on the web (`WebWidget`) and a renderer
  class on Qt and Textual (`qt=`, `textual=`), as above. Don't put a toolkit's widget in the app
  without such a view: the app then runs on one backend only. A widget that any app can use is a
  change to ComposeUI, which its
  [technical guide](https://ehmoussi.github.io/composeui/technical-guide/extending.html#add-a-widget)
  explains.
- **Not in the checked version:** a newer release or `main` can have it. Read the changelog.

Name the version or the commit that you checked, and say what you searched: "not found" is
not "not available". Do not choose widgets from memory or from an older answer: read the
catalog and the `__all__` of the version that you checked.

## Structure the app

- **Split the app into components,** views that each do one part of the work. A component
  connects the signals of its views and sets their validators in its
  `__attrs_post_init__`.
- **A component tells the app with a `Signal` field of its own**
  (`searched: cui.Signal[str] = Factory(cui.Signal[str])`), and the main view connects it to
  another component. The main view keeps the work of the whole app (`loaded`, menus, toolbars,
  dialogs), not the callback of each button. When a callback of the main view only calls a method
  of a component, move the connection into the component.
- **Never keep a parent or another component in a view field.** The app reads each view
  field as a child view, so a view that holds its parent makes the app loop forever as it
  starts. A callback asks for `main_view` instead.
- **Keep no state in a module or class variable.** On the web, each session builds its own
  main view, but all the users share a module or class variable.
- **Define each view at module level,** not in a function: `attrs` and `cattrs` read the
  types of its fields from the module. Keep the model and the jobs' functions in modules
  that import no view. Call `run` in the program's module, under
  `if __name__ == "__main__":`.
- **Split by the work, not by the number of lines.** Before you simplify an app, read which
  view connects each callback, and which code works around an older ComposeUI.

See https://ehmoussi.github.io/composeui/user-guide/building-views.html#structure-an-app

## Rules

- **Import the API once, with `import composeui as cui`,** and write `cui.FormView`,
  `cui.run`, `@cui.define_view`. Each name is also in its module of `composeui.core`, as the
  API reference shows: the objects are the same. The user guide and the example apps write
  `cui.<name>`.
- **Never import `PySide6`, Textual, or Starlette in the app's views:** the same views must
  run on every backend. Use `qtpy` if the app needs Qt itself. To adapt a view to the
  backend, ask `cui.renders(cui.MapView)`, or `cui.current_backend()`, as the views are
  built.
- **Decorate every view class with `@define_view`,** and give it typed fields. Fields are
  keyword-only. A class variable such as `app_title`, `extension`, `align`, `qt` (the window's
  size), or `web` (a page's width and card) configures the class and is not state. To change a
  field's default in a subclass, write its type again: `maximum: Optional[int] = 120`. Without the
  type, or without the decorator, ComposeUI raises a `TypeError`.
- **Keep a view's own value in a plain field,** such as `count: int = 0`: `self.count += 1` runs the
  reactive methods that read it, and no widget shows it. Tag it `OMIT` if a study must not save it,
  or can't, such as an array or a dataframe. The data that the whole app works on stays in the
  model.
- **A child view is a field that builds it:** `cui.child(MyView)`, or
  `cui.child(MyView, label="Name")` to set fields. For its share of its parent's room, or to leave
  it out of a study, write `cui.field(MyView, stretch=2)`, with `fill`, `stretch` or `omit`, or
  `cui.field(cui.child(MyView, label="Name"), stretch=2)`. `Factory`, from `attrs`, is only for a
  field that is not a view, such as a signal or a list. Never share one instance between views, nor
  between main views: on the web, each session has its own main view, and refuses another's view.
  Never set another view in the place of a child view shown: it raises an error.
- **Wire a view in `__attrs_post_init__`.** Call `super().__attrs_post_init__()` first,
  then set values and connect signals.
- **Views are reactive.** Set an attribute (`view.text = "..."`) and the renderer shows it.
  Never call `update()` or `refresh()`, and never touch a widget: the app's code does not
  see the toolkit.
- **Set a new list to change a view's list:** `view.points = [*view.points, point]`, or
  `view.points += [point]`. `append`, `pop`, `x[i] = ...`, and the like raise `TypeError` on
  a view's list, its inner lists too. A view's dict is the same: `view.filters |= {0: "Ada"}`
  sets a new one, and `update`, `x[k] = ...`, `del x[k]` and the like raise `TypeError`. A
  frozen item's lists, such as a `Series`' `x`, raise too: make a new item with
  `attrs.evolve`. A `RecordTableView`'s record changed in place is never seen: set new
  `records`.
- **Derive a field from other fields with `@reactive`** (`composeui.core.reactivity`), not with a
  callback on each of their signals. The method takes only `self`. The app runs it at start-up, then
  again once per event (a signal's callbacks, a user's edit, a web request, New, or Open) in which a
  view field or a task's state that it read in its last run changed. A method runs after the methods
  seen setting its inputs, else down the view tree, then in the order the class defines them. Define
  it after the methods that set its inputs: else it runs twice at start-up, and the log warns. Never
  set a field that the method reads, even to the same value: that raises `ReactiveLoopError`, so
  correct a field from itself in a signal's callback. A model's data and plain attributes are not
  inputs. A main view built without `Application` runs no method until `start_reactions(main_view)`.
  `reactive_inputs(view)` shows what each read. See
  https://ehmoussi.github.io/composeui/user-guide/reactive-methods.html
- **A signal callback asks for `view`, `main_view`, or `model` by parameter name,** and
  `connect` injects them. Spell the names exactly. With `signal.connect`, `view` is the
  signal's owning view, available even before an app is built. With `Application.connect`,
  it is the explicit `view` argument instead, and `main_view` (and a `ModelApplication`'s
  `model`) are the app's own, whatever signal emits. A standalone signal has no owning view: a
  callback's default is used for what is missing, or the call raises `ValueError` without one.
  A signal belongs to one view: giving it to another view raises `ValueError`.
  A callback may take fewer of the signal's arguments than it emits.
- **Check a form with a validator:** in a form row (a `Form...View`, such as
  `FormInputView`), `self.set_validator(self._check, self.text_edited)` where `_check` returns
  an error message or `None`; a plain `InputView` has no `set_validator`. For a check of
  several rows, `form.add_validator(check, *signals)`, with `rows=` for the rows it marks. Then
  call `form.check()` and read `form.is_valid`.
- **Give a number or date field its `minimum` and `maximum`, not a validator for its range:** the
  form row shows "At least 5" itself, and `form.is_valid` is `False`. It refuses a text that isn't a
  number or a date too. `invalid_text="From {minimum} to {maximum} fins"` replaces the message.
  `value` is still the number typed, so read `form.is_valid` before you use it.
- **Take a user's file with `FileUploadView`**, not a file path input, on a public app: it has no
  text field, so the user cannot type a path of the server. Connect `uploaded`, which gives an
  `UploadedFile`, and read its `path`. On the web, that copy stays for a job that reads it, until
  the session's end at the latest; `WebSettings.max_upload_size` sets the largest file (no limit
  with `--local`), and `WebSettings.max_study_size` the largest study that Open takes. With
  `multiple=True`, connect `files_uploaded`, which gives the files of one choice together.
  `drop_area=True` also takes the files dropped on the view, with the same signals.
- **Open a folder, a file or a page with `main_view.open_folder(path)`, `open_file(path)` and
  `open_url(url)`,** not a program of your own: on the web, that program would start on the
  server. Show a path with `main_view.display_path(path, roots=...)`. Each one adapts to where
  the app runs for its user, and tells the user why when it can't work. To hide a control that
  can't work, read `main_view.client` (`can_open_on_desktop`, `shares_files`, `multi_user`),
  not the backend: a web server on the user's computer starts with `--local`, or sets
  `WebSettings(client=ClientCapabilities.local())`.
  See https://ehmoussi.github.io/composeui/user-guide/users-computer-and-browser.html#open-folders-files-and-pages-for-the-user
- **Label what all users share with `main_view.browser_id`** to show each browser its own work,
  not with a session id or a cookie of your own: it stays across the browser's sessions for
  `WebSettings.browser_ttl`. It is the account's name on Qt and Textual. It is not a user:
  never grant access by it.
  See
  https://ehmoussi.github.io/composeui/user-guide/users-computer-and-browser.html#show-a-browser-its-own-work
- **Show a time with `when.astimezone(main_view.time_zone)`,** where `when` has a time zone, not
  with `astimezone()` alone: on the web, that gives the server's hours. `time_zone` is the
  browser's on the web, and None, the computer's own, on Qt and Textual.
  See
  https://ehmoussi.github.io/composeui/user-guide/users-computer-and-browser.html#show-times-in-the-user-s-time-zone
- **Read the logged-in user with `main_view.user`,** a `User` that a login proxy names in the
  header of `WebSettings(user_header=...)`: its `id`, and its `name` and `email` from
  `user_name_header` and `user_email_header`, each None when the proxy gives none. It is None
  without a login, and on Qt and Textual. Each user id gets its own sessions and `browser_id`.
  Grant access by `id` only, never by the name or the email. Never read the headers yourself.
  With `WebSettings(logout_url=...)`, the page has Log out: override `on_log_out` to ask first
  or `close()` the session, and call `log_out()` when the user can leave. A job that logs out
  at its end starts in `on_log_out` itself, so that a second click waits for it.
  See
  https://ehmoussi.github.io/composeui/deploying/deploying-behind-a-proxy.html#know-the-user-behind-a-login-proxy
- **Give the user a file with `DownloadView`**, or `main_view.download(...)` from a callback,
  not a `SavePathInputView`: on the web, a save path writes a file on the server, not on the
  user's computer. Its `content` returns the bytes, or a `DownloadedFile(filename, content,
  media_type)` to name the file at the click, and runs in a job with `in_job=True`. A job can't
  read the views: `prepare` reads them at the click and returns the arguments of `content`, or
  raises `ValueError` or `OSError` to refuse. `enabled_if` gives the button its condition. For a
  file too large to make first, it returns a `StreamContent(write)`: read the views in `content`,
  and give `write` only those values, as it runs later on its own thread. A test without a
  backend reads the files given in `main_view.downloads`.
  See https://ehmoussi.github.io/composeui/widgets/download.html
- **Pick a file on the server with `server_roots`** when the app needs the file where it is,
  not a copy: on the web, a file path input otherwise uploads a copy. The web lists only
  the files in those folders, and `path` is `None` for a path typed outside them: read
  `path`, not `text`. A form row then says why under the field (`outside_roots_text`).
  `restrict_to_roots=True` keeps Qt and Textual to the roots too, and `normalize_text`
  rewrites the typed text before `path` reads it. A table's path cell takes them too:
  `CellWidget.file_path(extensions, server_roots=(...))`; the web refuses a path typed
  outside them, and the cell, `rows` and `cell_edited` hold the text that
  `normalize_text` gives. A `FolderPathInputView` takes a folder, and a `SavePathInputView` a
  file to save, the same way; on the web, without `server_roots`, their path is typed. Give only
  folders that every user of the app may see.
- **Keep an uploaded file with `upload_folder`**, for example in a study's folder, rather than
  copying the session's copy before it goes: give it to the file path input, or to
  `CellWidget.file_path(...)`. The web then saves the upload there, under a free name, and never
  deletes it.
  See https://ehmoussi.github.io/composeui/widgets/file-and-folder-paths.html#files-on-the-server
- **Read a relative path from the study's folder with `base_folder`**, not the process's
  working folder: `path` reads the text from it, and a path picked inside it stays relative.
  See https://ehmoussi.github.io/composeui/widgets/file-and-folder-paths.html#relative-paths
- **Pick a path by the row's kind with `CellWidget.path_by(kind_column, editors)`**, when
  one column holds files to read, folders, and files to write: `editors` maps the kind
  column's text to `CellWidget.file_path`, `folder_path`, or `save_path`, and the cell's
  widget follows the kind the user picks. Read a cell's path with
  `table.cell_widget(row, column).path(text)`.
  See https://ehmoussi.github.io/composeui/widgets/table-cells.html#paths-by-the-row-s-kind
- **Give each row its own cell widget by overriding `cell_widget(row, column)`** on a
  `TableView` subclass, when no cell of the row tells which. Set what it reads before `rows`.
  See https://ehmoussi.github.io/composeui/widgets/table-cells.html#a-widget-per-row
- **Give a link cell a query of values that no column shows by overriding
  `link_query(row, column)`**, such as a record's field or the study's id. Assign `records`
  again when a value that it reads changes alone.
  See https://ehmoussi.github.io/composeui/widgets/table-cells.html#a-link-s-query-from-the-record
- **Keep filters, tabs and a table's sort in the page's address with `address_views()`** on the
  `PageView`, or on the `MainView` for the views beside every page and for an app without pages:
  return `{"kind": self.kind}`. A copied address opens the same view on the web, and a `LinkView`
  whose `query` has the key sets it on every backend. Read these views in a `@cui.reactive` method:
  their signals report only the user's changes. Declare no private value and no input of a study:
  any site can link to an address that sets them. See
  https://ehmoussi.github.io/composeui/widgets/organizing-the-window.html#links-that-keep-the-state
- **Give `allowed=AllowedUrls(hosts={...})` to `fill_from_url` for a URL from a user.** Without it,
  the import trusts the URL: any host, any redirect, and local files.
- **Import a Parquet file with `fill_from_frame(table, frame)`**, from
  `composeui.core.dataframesource`: the app reads the file with its own dataframe library.
  `table` is a `CSVSqliteTable`. It returns a generator: read it to its end to commit the rows,
  for example `for _ in fill_from_frame(table, frame): pass`.
- **Write a file the user names with `main_view.write_file(field, write)`**: a path typed
  in a save path input is never asked about by its picker. `write_file` asks before
  replacing a file that exists, once per file, then calls `write(path)`. Bind the data when
  the user saves: `functools.partial(write, data=...)`.
  See https://ehmoussi.github.io/composeui/widgets/dialogs.html#replacing-a-file
- **Ask for a password or a token in a `FormPasswordInputView`**, never in a `FormInputView`, whose
  text a study saves. Empty it once the app no longer needs it: `self.token.text = ""`. See
  https://ehmoussi.github.io/composeui/widgets/text-number-and-date-fields.html#password
- **Keep the state saveable.** `MainView.save_state` writes the views' fields with `cattrs`, which
  handles `datetime.date` and `datetime.datetime` as ISO 8601 text, and NumPy's numbers and arrays
  of numbers. A `set` is saved as a list. A new field must be serializable, or carry the `OMIT`
  metadata: the app logs a warning as it starts for a field whose type a study can't hold. The app's
  setup, such as a shortcut or a number field's `decimals`, carries `OMIT`. Text that the code sets,
  not the user, carries `UI_TEXT`, and so does what the app shows now, such as a progress bar: Open
  keeps it and New sets it back. Add `SESSION` for a reload and an idle web session to keep it.
  Where the user is, such as a tab shown, carries `SESSION` with `OMIT`: a reload and an idle web
  session keep it, a study doesn't. A field that a subclass declares again keeps the tags, checks
  and place of its base's field. A new or removed field needs no new version. To rename or move a
  field, raise the main view's `state_version`, and upgrade an older study in `migrate_state`. Older
  versions of the app then refuse the new studies. Open leaves out a saved value that the views no
  longer take, such as a choice no longer offered, and warns the user in the notification bar. A
  load sets the fields without emitting their signals: connect `MainView.loaded`, emitted as the app
  starts and after New and Open, to give again what a study does not hold, such as a large table's
  source. A reload and a woken web session set what the app showed (`SESSION` with `UI_TEXT`) before
  `loaded`, and where the user is (`SESSION` with `OMIT`) after it, then emit
  `MainView.session_restored`: give there what depends on the user's place. To act after the user
  saved the study, connect `MainView.saved`, not `file_menu.save.triggered`, which also comes when
  nothing is saved. See
  https://ehmoussi.github.io/composeui/user-guide/saving-and-loading-state.html
- **Override `MainView.build_initial_view` if the constructor needs arguments.** Return a
  new view of the same class with its starting values, without reusing live child views.
  ComposeUI uses it for Open, New, `--reload`, and web session restore.
- **Ask before replacing the study.** New, Open and Exit ask before they lose unsaved
  changes. An action of the app's own that replaces the study calls
  `main_view.ask_discard_changes(proceed)`, which calls `proceed()` at once when nothing is
  lost. What the app does on its own as the study starts (setup, `loaded`, `session_restored`,
  and the jobs they start) is not a change; a job the user starts is.
  See https://ehmoussi.github.io/composeui/user-guide/saving-and-loading-state.html#unsaved-changes
- **Autosave on the desktop** with `autosave = True` on the main view: Qt and
  Textual save the unsaved work every `autosave_interval` seconds, and offer to restore it
  after a crash.
  `app_id` gives its folder a fixed name; without it, the folder is named after the main
  view's class (and a script's file).
  See https://ehmoussi.github.io/composeui/user-guide/saving-and-loading-state.html#autosave
- **Run slow work in jobs** (`main_view.jobs.start(work, *args)`), not in a callback: a
  callback blocks the UI. The function of a job never touches a view. Connect `finished`,
  `failed`, and `progress` (`job.report_progress(value)`), which emit on the main thread.
  A job can report often: on Qt and Textual, the reactive methods run once for the values
  that a busy main thread gets together. To stop a canceled job from a helper, call
  `job.raise_if_canceled()`.
  Raise `RefusedError` for an expected refusal only. For a function that a view runs again
  and again, create `self.jobs.task(work)` once in `__attrs_post_init__`, not as a field; in
  a view that is not the main view, `self.build_task(work)`. A task's `progress` holds the
  last value only: connect `task.progress_reported` to get each one, e.g. output to append.
  Let the task set its controls' state: `task.disables(*views)` and
  `task.cancel_with(stop)`, rather than enabling them in each callback. The task owns their
  `is_enabled`: a view's own condition goes in `disables(view, enabled_if=lambda: ...)`,
  never in a reactive method that sets `is_enabled` too. For a run that the user must wait for,
  such as an import, `task.show_progress(dialog)` opens a `ProgressDialogView` while it goes on. For
  a long calculation, build the task
  with `asks_before_close=True`: New, Open and Exit then ask before they stop it. For a chart that
  a run changes all the time, build the task with
  `display_delay=cui.DisplayDelay(longest=0.1)`: the web page then waits 0.1 s at most between
  two requests for the changes, not 0.3 s. For an input that
  changes quickly, such as a slider, call `task.start_latest(*args)`: it replaces the
  current run, and a replaced run's result never shows. A reactive method can call it, but
  must not read the state of the task that it starts. A run that fails clears `task.result`:
  to keep a result after a failure, copy it in a `finished` callback. To poll a server or a
  folder, build the task with `every=seconds`, not a loop of `job.sleep`: it repeats until
  `task.cancel()`, with a longer wait after failures, and New and Open stop it, so start it in
  a `loaded` callback.
  See https://ehmoussi.github.io/composeui/user-guide/threads.html and
  https://ehmoussi.github.io/composeui/user-guide/tasks.html
- **Run an external program with `job.run_program(command, on_output=job.report_progress)`**,
  not `subprocess` by hand: it returns the exit code, and stops the program when the job is
  canceled. On Windows, it doesn't stop the programs that the program started. A Python
  program sends its output late through a pipe: set `PYTHONUNBUFFERED=1` in its `env`.
  See https://ehmoussi.github.io/composeui/user-guide/threads.html#run-an-external-program
- **Call a long Python computation with `job.call_in_process(function, *args)`**, not a
  `ProcessPoolExecutor`: it returns the function's result, and stops the process when the job is
  canceled. Put the function in a module of its own, not in the app's main file. For its
  progress, make it a generator, and pass `on_progress=job.report_progress`. See
  https://ehmoussi.github.io/composeui/user-guide/threads.html#call-a-function-in-another-process
- **Load the data every user reads once,** with `@shared_data` (`composeui.core.shared`) on a
  function that takes only its job, passed to `self.jobs.task`. Never load a user's private
  data with it, nor take the session's input. Return a Polars frame (each session gets a
  clone), a pandas frame with copy-on-write on, a NumPy array, immutable values, or a tuple or
  a frozen `attrs` class of them, such as one of two frames: a list or a dict is refused
  (`SharedDataError`). Tests that change the data call `forget()`.
- **Put the work that no session owns in a service** (`composeui.core.services`): a connection
  or a poller that the sessions share, or computations that go on after their browser is closed.
  `@service` decorates a generator function that takes a `ServiceContext` and yields one value;
  pass it to `run(..., services=[...])`. In a session's job, `the_service.relay(job, function)`
  starts a job of the service and waits for its result, and `the_service.call(job, function)` runs
  a short function. Never use the value outside these functions, nor connect a session to its
  signals: write to a `shared` database to tell the sessions. Each app runs its own services. A
  test has no `run`: it starts them with `with Application(..., services=[...]) as app:`, or, for
  the jobs of a main view that no app built, such as `MainView()`, with `running_services(...)`
  (`composeui.core.services`). At its end, each block raises `ServiceError` for a service whose
  setup still fails, or whose function failed after its `yield`.
  See https://ehmoussi.github.io/composeui/user-guide/shared-by-sessions.html#services-of-the-app
- **Limit heavy work across sessions** with a module-level `JobSlots(n)`
  (`composeui.core.jobs`): in the job's function, `with SLOTS.slot(job, on_wait=...):` runs
  the block once a slot is free, first come first served. `on_wait` gets the job's place in
  the line, in the job's thread. A job canceled while waiting raises `JobCanceledError`.
  Call it only in the job's function, one slot per job.
  `SLOTS.move_ahead(job, can_pass=...)` moves a waiting job ahead of the waiting jobs it can
  pass, such as those of its own session; the others keep their places.
  See
  https://ehmoussi.github.io/composeui/user-guide/threads.html#a-limit-on-the-jobs-that-run-at-once
- **Keep the model out of the views.** The optional model (`Model`, `DatabaseModel`) holds
  the data and knows no view. The app gives it to `run` with `build_model=` and
  `setup_model=`. A `DatabaseModel` declares databases, never tables of its own: a
  `SqliteDatabase` declares the tables (`model.study.runs.add(...)`). At most one is
  `per_session`, saved in the study. A `shared` one is the process's, for every session,
  outside the study; with `fill`, call `ready(job)` in a job before a query. A write to it
  emits its tables' `changed` in the other sessions within 2 seconds (at `Jobs.wait` in a
  test), not at once. With `location`, its `migrations` run in one transaction without foreign
  keys: delete the rows that refer to a deleted row too. Once a new version of the app upgraded
  the file, the queries of a process that opened it before raise `DatabaseVersionError`: its
  window or page tells the user, unless the app catches it. Batch inserts
  and CSV imports (`insert_batches`, `CSVSqliteTable`, `fill`, `fill_from_file`,
  `fill_from_url`) commit once their generator is read to the end. Pass only trusted URLs.
  To read two of these generators in turn in one job, put both in one
  `with model.study.connection():`, else the one that starts first can commit a part of the other.
  A callback that uses `connection()`, `fetch`, `fetch_one` or `fetch_column` waits for a
  job's open transaction, and on the web raises `RuntimeError` if that job reports its
  progress in it. So write a job's rows in its function, disable the views that write while it
  runs (`task.disables`), and never write to a table in a job that holds a lock which a callback
  takes: on the web, the write waits for the page to emit `changed`. Read meanwhile with
  `with table.reading() as db:` (the rows committed only).
  See https://ehmoussi.github.io/composeui/user-guide/sqlite-model.html and
  https://ehmoussi.github.io/composeui/user-guide/csv-import.html
- **Show more than about 1,000 rows in a `SourceTableView`,** on a `ListSource`, a `SqliteSource`
  (`table.source()` for a CSV table), or a `DataFrameSource`. A `TableView` or a `RecordTableView`
  is then slow on the web and Textual. A `SourceTableView`'s cells take no edit and no widget.
  Set a source's new `frame` on the main thread.
  See https://ehmoussi.github.io/composeui/widgets/large-tables.html
- **Give a chart's axes as `Axis` objects:** `ChartView(x=Axis("Time", unit="s"),
  y=Axis(scale=Scale.LOG))`. An `Axis` does not change: set a new one, such as
  `chart.y = attrs.evolve(chart.y, scale=Scale.LOG)`. A study does not save the axes.
  `Axis(minimum=0)` starts an axis at 0, its other end fitting the data.
  `bar_mode=BarMode.STACKED` stacks a chart's bars, on linear y axes.
  `horizontal=True` lays the bars of a chart of bars alone along `y`, at the bottom, with `x`
  down the left side.
  `Axis(scale=Scale.TIME)` shows the x as dates: give a series' x as `datetime.date` or
  `datetime.datetime` (held as seconds since 1970, in UTC).
  `y2` is a second y axis, at the right: put a series or a horizontal `ReferenceLine` on it
  with `on_y2=True`.
- **Make a chart's series with `Series.line(name, x, y)`, `Series.scatter(name, x, y)`,
  `Series.bars(name, values)` or `Series.histogram(name, edges, heights)`,** each of its own
  class (`LineSeries`, `ScatterSeries`, `BarSeries`, `HistogramSeries`), with its kind's
  options only. `chart.series` is a `list[AnySeries]`. A chart mixes them, such as a line over
  bars. A histogram needs an x axis of
  numbers, not `categories`, and one height fewer than its edges; `histogram(samples, edges)`
  of `composeui.core.histogram` computes the heights.
  A `ChartView` has no `kind`: each series has its own. With `categories`, a series' x
  is the index of a category. A line joins its points in the order given: sort them by x, unless
  the curve goes back, such as a loop. `series_of` and `points_of` from
  `composeui.core.dataframesource` read a chart's line or a map's points from a frame.
  On Qt and the web, a Shift-drag on a `ChartView` emits `range_selected` with the lower and
  upper x values as floats. Use them, for example, to filter a table.
  A click in the legend hides a series there: `hidden_series` lists the keys of the hidden
  series, and `series_toggled` emits a key and whether the user hid it. A series' key is its name.
  Give `key="TE"` to one whose name changes, such as `f"TE ({time} s)"`. Do not add check boxes
  that rebuild `series` to hide one.
  `region` is the part that a `ChartView` or a `HeatmapView` shows: set
  `chart.region = ChartRegion(x=(10, 20))` to zoom, `None` to show all the data.
  `region_changed` tells the user's zoom only, without arguments. A study does not save it.
  On Qt and the web, a toolbar over them has Zoom, Pan, Reset View and Save Image. Its buttons set
  `drag_mode` (`DragMode.ZOOM` or `DragMode.PAN`). `show_toolbar=False` hides it, also on a
  `PieChartView`, whose toolbar has Save Image alone.
  See https://ehmoussi.github.io/composeui/widgets/charts.html,
  https://ehmoussi.github.io/composeui/widgets/chart-axes.html and
  https://ehmoussi.github.io/composeui/widgets/chart-interactions.html
- **Use `HeatmapView` for a grid of values colored by a `ColorScale`,** not a `ChartView`:
  `grid=HeatmapGrid(values, columns=[...], rows=[...])`, a row of values for each row label.
  The labels are names, or numbers in increasing order; `None` or NaN leaves a cell empty. Set
  a new `HeatmapGrid` to draw it again: a study does not save it. Its axes are linear, without
  bounds. `clicked` gives the indexes of the column and the row.
  See https://ehmoussi.github.io/composeui/widgets/pie-charts-and-heatmaps.html#heatmaps
- **Set the spacing, the bands and the inversion on the `ColorScale`,** not on your data:
  `ColorScale.sequential(spacing=cui.LogSpacing())` for values over 0 that cover several powers of
  ten, `cui.SymlogSpacing(threshold=...)` for values of both signs, `bands=8`, `is_inverted=True`.
  To let the user choose, add a `ColorScaleForm`, or a `ColorScaleDialog` that a button opens. Give
  its `scale` to the views in a reactive method. A study saves these choices.
  See https://ehmoussi.github.io/composeui/widgets/color-scales.html#let-the-user-choose-the-colors
- **Build a dashboard's filters with `column_filter(cls, column, ...)`**, from
  `composeui.core.dashboard`, on a choice, a range slider or a date range. Fill them from the
  whole frame with `fill_filters(view, frame)` in one reactive method, and read the rows that they
  keep with `filtered(frame, view)` in another. Show the rows with `show_frame(table, rows)`,
  count them by category with `counts_of`, read a user's file with `read_frame`, and give them
  to a `DownloadView` with `frame_content`.
  See https://ehmoussi.github.io/composeui/user-guide/dashboards.html
- **Use `DrawingView` for a diagram of shapes,** not an image or a `ChartView`. Set a new
  `shapes` list of `LineShape`, `PolylineShape`, `PolygonShape`, `CircleShape`, `ArrowShape`,
  `DimensionShape`, and `TextShape` to redraw it. Its y axis goes up. Set `bounds` when a shape
  moves, so that the scale stays the same.
  See https://ehmoussi.github.io/composeui/widgets/showing-results.html#drawing
- **Use `MapView` for geographic points and areas**, not `ChartView`:
  `MapPoint(latitude=..., longitude=...)`, or `MapMarker(..., value=..., radius=..., text=...)`.
  `color_scale` colors each `value`, and a legend shows the scale. `radius` is in pixels. `text`
  shows on hover, as plain text. The points are translucent: set `point_opacity=1` on the map for
  the colors of the legend. `center=None` and `zoom=None` fit the points and the areas. For points
  all around the world, set `world_longitude` to the longitude to keep in the middle, such as 160
  for the Pacific. To let the user select points, give each `MapMarker` a `key` and the map a
  `selection_mode`: `selected_keys` takes a table's `selected_ids`, and `selection_changed` emits
  the keys. For regions such as towns, set `areas` to
  `cui.areas_of("towns.geojson", key="code", text="name", values={"75": 3.2})`. `key` and `text` are
  properties of the GeoJSON, and `values` gives each area's value by its key. The areas have
  `area_color_scale`, `area_legend_title`, `area_value_format` and `area_opacity`, `area_clicked`,
  and share `selection_mode` and `selected_keys` with the points. Read the file once, and set new
  values with `attrs.evolve(area, value=...)`. For tens of thousands of points, count them in
  hexagons: with `grid = cui.HexagonGrid(width=500, latitude=40.7)` (meters, degrees), set `areas`
  to `grid.areas(grid.count(latitudes, longitudes))`. The study saves the viewport and
  `selected_keys`, not the points and the areas: build them again from the model after a load.
  Textual shows no map. Follow OpenStreetMap's tile policy. For another server, set `background` to
  `cui.TileServer("https://tiles.example.org/{z}/{x}/{y}.png", attribution="© Example")`, and agree
  to it on the web with `cui.WebSettings(page_needs=needs)`, where `needs` is
  `cui.PageNeeds(data_from=["https://tiles.example.org"])`.
  `background=cui.CountryOutlines()` draws the countries without a network, and `None` nothing.
  A map whose tiles don't come shows the countries by itself.
  See https://ehmoussi.github.io/composeui/widgets/maps.html
- **Use `MeshView` for a 3D mesh,** with the `mesh` extra (the `vtk` extra on Qt): assign a
  new `Mesh(points, cells, groups)` to change it; its arrays are read-only. To change its
  fields alone, such as at each step of a computation, assign `mesh.with_fields({name: field})`:
  it has these fields only, and copies no points or cells.
  `Mesh.from_meshlane` makes one of a meshlane or meshio mesh, such as a MED file that it
  reads, `Mesh.from_medcoupling` one of a MEDCoupling mesh, `Mesh.from_mefikit` one of a mefikit
  mesh, and `Mesh.from_vtk` one of a VTK or PyVista dataset, whose blocks, if any, become groups.
  Each keeps the other library's fields (`fields=` names those to keep;
  `from_medcoupling(mesh, fields=[...])` takes `MEDCouplingFieldDouble`s). `camera=None` fits
  the cells drawn at the view's size, a `CameraPreset` or a `CameraSide` fits them from its
  side, and a `MeshCamera` stays; after `camera_changed`, `camera` is a `MeshCamera`, and
  `view.fit_camera()` fits the cells again from its side.
  `clicked` emits a `MeshPick`: the numbers `cell` and `point` from 0, in the mesh's order,
  `group` (the shown one, or `None`) and `groups` (all of the cell's). Where the mouse rests, a
  text shows them with the exact value of the field shown: `hover_texts` sets its lines, and
  `{}` turns it off. `other_cells` draws the cells outside
  `shown_groups`. `Mesh(..., fields={name: MeshField(values, on=FieldLocation.POINTS)})` holds
  fields, on `POINTS`, `CELLS` or `CORNERS` (a row per corner of each cell, in the cells'
  order); `shown_field`, `shown_component` (`None`: the magnitude), `field_range` and
  `color_scale` color the mesh by one, with a legend, whose values `value_format` writes.
  `deformation` names a field on the
  points, of 2 or 3 components, that moves the points, times `deformation_scale`.
  `undeformed=cui.UndeformedEdges()` or `cui.UndeformedSurface(opacity=0.3)` draws the mesh before
  its deformation too, in grey. The study
  saves the camera, `shown_groups`, `other_cells`, `shown_field`, `shown_component`,
  `deformation` and `deformation_scale`, not the mesh: build it
  again from the model after a load. Qt and the web draw it, Textual doesn't.
  See https://ehmoussi.github.io/composeui/widgets/meshes.html and
  https://ehmoussi.github.io/composeui/widgets/meshes-from-other-libraries.html
- **Read an empty number field as `None`,** such as for no limit, once `form.is_valid`: a text that
  isn't a number gives `None` too. A `FloatInputView` takes no "inf", "nan" or "1_000" from the
  user, and reads a comma as a decimal point. See
  https://ehmoussi.github.io/composeui/user-guide/forms.html#decimal-numbers
- **Mark user-visible text for translation** with `T("...")` or `self.tr("...")`
  (`cui.T`). Join translated text with `join_text(separator, parts)`,
  not `str.join`, whose result stays in its language. A catalog translates the text of the code,
  such as `"{n} rooms"`, not the formatted text, such as `"3 rooms"`.
  See https://ehmoussi.github.io/composeui/user-guide/translation.html
- **Show a failure with `main_view.notify(message, LogType.ERROR)`**, not the status bar,
  whose message goes after a few seconds: the error stays above the page until the user
  closes it. Keep the status bar for a passing message, such as "Saved". ComposeUI shows its
  own failures and a model's refusals (`refusing`) this way. For what the user waits for in
  another window, such as the end of a long run, use `main_view.notify_system(message, kind)`:
  the system shows it too while the app isn't in front (on the web, once a click's callback
  called `ask_system_notifications`). See
  https://ehmoussi.github.io/composeui/user-guide/main-view.html#notifications
- **Ask a confirmation with `dialog.ask(on_accept, on_reject=None)`**, not a field that
  keeps what the dialog is about: it opens the dialog and calls one function once the user
  answers. `dialog.forget()` closes it without calling either.
- **Type a form dialog:** subclass `TypedFormDialogView[YourForm]` with
  `form: YourForm = cui.child(YourForm)`. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#form-dialogs
- **Use a content dialog for a dialog that is not a form**, such as a table to pick from:
  subclass `ContentDialogView[YourView]` with `content: YourView = cui.child(YourView)`.
  The app sets `is_accept_enabled`. To keep the dialog open on OK, override `accept()` and
  call `super().accept()` only to close it. For a view to read only, set
  `kind=DialogKind.MESSAGE` (OK alone, Escape accepts) and `accept_text="Close"`. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#content-dialogs
- **Use a `BlankDialogView[YourView]` for a dialog without OK and Cancel:** it shows only its
  `DialogButtonView` fields, or no button. Escape closes it unless `can_dismiss=False`. The app
  closes it with `forget()`. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#blank-dialog
- **Widen a form, content or blank dialog** for each backend that the app runs on, such as for a
  table of many columns or a chart: `qt=cui.QtDialog(size=(900, 600))` in pixels
  (`size=(900, None)` sets the width only: the height follows the content),
  `textual=cui.TextualDialog(width=140)` in columns, and
  `web=cui.WebDialog(width=cui.PageWidth.WIDE)` (or `FULL`, or pixels: `width=700`). A subclass
  writes the type: `qt: cui.QtDialog = cui.QtDialog(size=(900, 600))`. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#dialog-width
- **Limit the height of a form, content or blank dialog** with `max_height=400`, in pixels on every
  backend: its text and its view scroll between its title and its buttons. Without it, a long
  dialog stops at the edge of the screen. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#dialog-height
- **Give a dialog buttons of its own**, such as Apply, as `DialogButtonView` fields of a
  form or content dialog: a click leaves the dialog open unless `closes=True`, and waits for
  the checks unless `checks=False`. Check any view the dialog shows with
  `dialog.add_check(validator, *signals)`, where the validator returns a message or `None`.
  Save from `accepting` (OK, the dialog still open) or from a button's `clicked`, inside
  `with dialog.refusing("...{error}"):`, so that a model's refusal shows in the dialog and
  keeps it open. Tell the user of a success while the dialog is open with
  `dialog.show_message(...)`, not the status bar, which the dialog hides. See
  https://ehmoussi.github.io/composeui/widgets/dialogs.html#buttons-and-checks-of-a-dialog
- **Support Python 3.9 in view fields.** Write `Optional[int]` and `Union[int, str]`, not
  `int | None`, because `attrs` and `cattrs` evaluate the annotations at runtime. Start
  every module with `from __future__ import annotations`, and do not quote annotations.
- **Test the views without a backend.** Build the app with `Application(build_main_view=...)`
  (or `ModelApplication`) from `composeui.core.application`, not the main view alone, so
  that callbacks get `main_view` and `model`. Set a field, emit its signal, and check the
  fields; call `main_view.jobs.wait()` for the jobs' results. Test a component in a main
  view that holds only it, then the whole app. Build two apps and check that they share no
  state.
  See https://ehmoussi.github.io/composeui/user-guide/testing.html and
  https://ehmoussi.github.io/composeui/user-guide/testing-services-and-models.html

## Where to look

- Which widget to use, and how: https://ehmoussi.github.io/composeui/widgets.html
- Core concepts, views, layout, forms: the user guide,
  https://ehmoussi.github.io/composeui/user-guide.html
- Complete apps to copy from: the examples guide,
  https://ehmoussi.github.io/composeui/examples-guide.html
- Public names: the `__all__` of each `composeui.core` module, and of `composeui` for the
  modules that apps use (see
  "Find what ComposeUI already has")
- Exact signatures: the API reference, https://ehmoussi.github.io/composeui/api/index.html
- What changed in each release: the changelog,
  https://github.com/ehmoussi/composeui/blob/main/CHANGELOG.md
