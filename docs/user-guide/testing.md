# Testing your app

The views hold the whole state of the UI, so most tests need no backend. A test builds the
app, acts as the user does on the views, and checks their fields. The tests run with
[pytest](https://docs.pytest.org/), and without a window, a terminal, or a browser. These sections
cover views, components, forms, jobs, services, downloads, models, and the backends.

## Test the views

Build the app with `Application` from `composeui.core.application`, the application of
`composeui.core`. Then do what the user does, and check the fields:

```python
from attrs import Factory

from composeui.core.application import Application
from composeui.core.view import InputView, MainView, define_view


@define_view
class GreetingInputView(InputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.text_edited.connect(self._on_name_changed)

    def _on_name_changed(self, text: str, *, main_view: MainView) -> None:
        main_view.status_bar.show_message(f"Hello, {text}!" if text else "")


@define_view
class HelloMainView(MainView):
    app_title = "Hello ComposeUI"
    extension = ".hello"

    greeting: GreetingInputView = Factory(GreetingInputView)


def test_the_status_bar_greets_the_name_typed() -> None:
    app = Application(build_main_view=HelloMainView)
    app.main_view.status_bar.timeout = 0  # the message stays until the next one

    app.main_view.greeting.text = "Ada"  # as the user types, a renderer sets the text,
    app.main_view.greeting.text_edited.emit("Ada")  # then emits the signal

    assert app.main_view.status_bar.message == "Hello, Ada!"
```

- **Build the app, not only the main view.** The app gives each callback the `main_view` and
  the `model` that it asks for. Without the app, a callback that asks for `main_view` raises
  `ValueError`. The app also starts the [reactive methods](reactive-methods.md) of the main view. A
  main view built without the app runs none of them until `start_reactions(main_view)`, from
  `composeui.core.reactivity`.
- **Act as the user.** When the user edits a field, the renderer sets the view's field,
  then emits its signal. So set the field, then emit the signal, for example `text` then
  `text_edited`. For a button, emit `clicked`. For a menu or toolbar action, emit
  `triggered`.
- **Check the fields.** For example `status_bar.message`, `notification.message` for an
  error, the `text` of a label, the `rows` of a table, or `is_enabled`.
- **Keep the messages.** The status bar clears a message after its `timeout`, in a timer of
  its own, and a notification clears an information too. With a `timeout` of 0, the message
  stays, so a slow test still sees it. A notification's warning or error always stays.

## Test a component

Test a [component](building-views.md#structure-an-app) in a main view that holds only it.
Then test the app that connects the components:

```python
from attrs import Factory

from composeui.core.application import Application
from composeui.core.view import MainView, define_view


@define_view
class SearchBarHost(MainView):
    search_bar: SearchBar = Factory(SearchBar)  # the component of "Structure an app"


def test_the_search_bar_says_what_to_search() -> None:
    app = Application(build_main_view=SearchBarHost)
    search_bar = app.main_view.search_bar
    searches = []
    search_bar.searched.connect(lambda query: searches.append(query))

    search_bar.query.text = "steel"
    search_bar.query.text_edited.emit("steel")
    search_bar.search.clicked.emit()

    assert search_bar.search.is_enabled
    assert searches == ["steel"]


def test_two_apps_share_no_state() -> None:
    first = Application(build_main_view=SearchMainView)  # the app of "Structure an app"
    second = Application(build_main_view=SearchMainView)

    first.main_view.search_bar.query.text = "steel"
    first.main_view.search_bar.search.clicked.emit()

    assert first.main_view.last_search.text == "Last search: steel"
    assert second.main_view.last_search.text == "No search yet"
```

- **The host is a main view,** so that the app injects `main_view` into the component's
  callbacks, as it does in the whole app.
- **Two apps share no state.** On the web, each session builds its own main view. A test
  with two apps finds state that a module or class variable shares between them.

## Test a form

A form runs its checks without an app. `check()` runs them all, as a Save button does
before it acts. `is_valid` then tells whether they pass, and each row's `log_message` holds
its error:

```python
from typing import Optional

from composeui.core.view import FormView, FormInputView, child, define_view


@define_view
class NameRow(FormInputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.set_validator(self._check_name, self.text_edited)

    def _check_name(self) -> Optional[str]:
        return "A name is required" if self.text == "" else None


@define_view
class PipeForm(FormView):
    name: NameRow = child(NameRow, label="Name")


def test_a_pipe_needs_a_name() -> None:
    form = PipeForm()

    form.check()

    assert not form.is_valid
    assert form.name.log_message == "A name is required"


def test_a_named_pipe_is_valid() -> None:
    form = PipeForm()
    form.name.text = "Main pipe"

    form.check()

    assert form.is_valid
```

See [Check a form](building-views.md#check-a-form).

## Test the jobs

No event loop runs in a test, so the results of the [jobs](threads.md) wait.
`main_view.jobs.wait()` waits for the jobs, then emits their signals on the test's thread:

```python
from attrs import Factory

from composeui.core.application import Application
from composeui.core.jobs import Job
from composeui.core.view import ButtonView, LabelView, MainView, child, define_view


def count_rows(job: Job[int], count: int) -> int:  # in its thread
    return count


@define_view
class CountMainView(MainView):
    count: ButtonView = child(ButtonView, text="Count")
    result: LabelView = Factory(LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.count.clicked.connect(self._count)

    def _count(self) -> None:
        job = self.jobs.start(count_rows, 3)
        job.finished.connect(self._show)

    def _show(self, rows: int) -> None:
        self.result.text = f"{rows} rows"


def test_count_shows_the_rows_once_its_job_is_over() -> None:
    app = Application(build_main_view=CountMainView)

    app.main_view.count.clicked.emit()
    app.main_view.jobs.wait()  # the job's signals then emit, on the test's thread

    assert app.main_view.result.text == "3 rows"
```

- **Make the work fast.** Replace a slow computation or a long wait with
  `monkeypatch.setattr`, for example a constant that sets the duration of a step.
- **A task too.** `jobs.wait()` also gives a [loading task](threads.md#reusable-loading-tasks)
  its outcome, so its `finished` or `failed` callbacks run.
- **One task, while others go on.** `jobs.wait()` returns only once every job is over. To check
  the app while a long job goes on, give `until` a condition, such as
  `jobs.wait(until=lambda: not loader.is_running)`. The call emits the results one at a time,
  and returns once the condition is true. The results that come after wait for a later call.
  The condition can also be one that the job's thread makes true, such as an event that it
  sets: `jobs.wait(until=started.is_set)`.
  If the condition is still false after `timeout`, `wait` raises `TimeoutError`.
- **Another session's write too.** When another model writes to a
  [shared database](sqlite-model.md#a-database-shared-by-every-session), `jobs.wait()` emits
  the `changed` of its tables, also with no job running. So a test can check that a page shows
  another session's write.

## Test a service

A test has no `run`, so the app's [services](threads.md#services-of-the-app) don't start by
themselves. Build the app in a `with` block: the block starts the services that the app gets as
`services=[...]`, and stops them at its end:

```python
from collections.abc import Iterator

from composeui.core.application import Application
from composeui.core.jobs import Job
from composeui.core.services import ServiceContext, running_services, service
from composeui.core.view import ButtonView, LabelView, MainView, child, define_view


class Station:
    def temperature(self) -> float:
        return 21.5


@service
def weather(context: ServiceContext) -> Iterator[Station]:
    yield Station()


def read_temperature(job: Job[float]) -> float:  # in its thread
    return weather.call(job, Station.temperature)


@define_view
class WeatherView(MainView):
    measure: ButtonView = child(ButtonView, text="Measure")
    temperature: LabelView = child(LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.measure.clicked.connect(self._measure)

    def _measure(self) -> None:
        job = self.jobs.start(read_temperature)
        job.finished.connect(self._show)

    def _show(self, degrees: float) -> None:
        self.temperature.text = f"{degrees} °C"


def test_measure_shows_the_temperature_of_the_station() -> None:
    with Application(build_main_view=WeatherView, services=[weather]) as app:
        app.main_view.measure.clicked.emit()
        app.main_view.jobs.wait()

    assert app.main_view.temperature.text == "21.5 °C"


def test_the_station_gives_a_temperature() -> None:
    main_view = MainView()
    temperatures: list[float] = []
    with running_services(weather):
        job = main_view.jobs.start(read_temperature)
        job.finished.connect(temperatures.append)
        main_view.jobs.wait()

    assert temperatures == [21.5]
```

- **A service without an app.** `running_services(...)`, from `composeui.core.services`,
  starts the services that it gets in the same way. The jobs of a main view that no app built,
  such as `MainView()`, ask them, and so do the jobs of an app built without the service. Use it
  to test a service, or the code that calls it, without the app. Outside a block, these jobs'
  calls raise `ServiceError`.
- **Each app has its own.** Each app runs its own services: two tests' apps share nothing, even
  in one process. An app built without its block starts no service. A job of it that calls a
  service waits until it is canceled: cancel it at the end of the test, or build the app in a
  `with` block.
- **A call before the block waits.** Once the app is built, a call to one of its services waits
  for the block, also from a job that the main view starts as it is built. If no block starts the
  service, `jobs.wait()` raises `TimeoutError` after its `timeout`, and the error names the
  service.
- **One block at a time.** Two blocks of `running_services` can't run the same service at once:
  the second raises `RuntimeError`, as a job of no app couldn't choose between them. An app's
  `with` block can't start its services twice either.
- **The end of the block.** The services stop as they do when the app stops: the threads of
  their jobs end, then their function goes on after its `yield`. After the block, no job of a
  service still runs, unless the log says so. For example, a job in a command that the test
  replaces with a fake has ended before the test removes the fake. The block waits about 5
  seconds for the services, then stops the programs that jobs still run, and waits 1 second
  more. It logs a service that doesn't end in time, or whose jobs still run: its thread and
  theirs go on.
- **A service that failed.** At its end, the block raises one `ServiceError` that names each
  service whose setup still fails, or whose function failed after its `yield`. When the test then
  fails too, such as on the `TimeoutError` of `jobs.wait()`, it ends on the `ServiceError`: Python
  shows the test's error above it. Nothing else raises:
  - a setup that failed and then worked;
  - a setup that the end of the block makes leave early;
  - a test that calls `pytest.skip`, `pytest.fail` or `pytest.xfail` in the block, or raises
    `unittest.SkipTest`: it ends as it would without the services.

  To test a service that fails, put the block in `pytest.raises(ServiceError)`.
- **Not around `run`.** A backend's application starts the services itself as it runs. Inside a
  `with` block, they would start twice: on Qt and Textual, `run` raises `RuntimeError`, and on the
  web the server doesn't start.
- **On the web.** The test client starts the services while it is open as a context manager
  (`with TestClient(...)`). Don't also build the app in a `with` block: the server would refuse
  to start the services a second time. The test client only logs the errors of the services.

## Test a download

Without a backend, the files that the app gives with a [`DownloadView`](widgets.md#download) or
`main_view.download` stay in `main_view.downloads`, in order. Each is a `DownloadedFile`, with its
`filename`, its `content`, and its `media_type`:

```python
from composeui.core.application import Application
from composeui.core.view import DownloadView, MainView, child, define_view


@define_view
class ExportMainView(MainView):
    export: DownloadView = child(DownloadView, text="Export", filename="pipes.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self._pipes_csv

    def _pipes_csv(self) -> bytes:
        return b"name,length\nFeed,12.5\n"


def test_export_gives_the_pipes_as_csv() -> None:
    app = Application(build_main_view=ExportMainView)

    app.main_view.export.clicked.emit()

    (file,) = app.main_view.downloads
    assert (file.filename, file.content) == ("pipes.csv", b"name,length\nFeed,12.5\n")
```

With `in_job=True`, call `app.main_view.jobs.wait()` after the click: the file is given once its
job is over.

A [`StreamContent`](widgets.md#large-files) holds no bytes. Give its `write` an `io.BytesIO`,
then read what it wrote: `file.content.write(buffer)`, then `buffer.getvalue()`.

## Test with a model

Build the app with `ModelApplication`, with the `build_main_view=`, `build_model=`, and
`setup_model=` that you give `run`, by keyword. A fixture builds the app for each test, and
closes the model after it:

```python
from collections.abc import Iterator
from pathlib import Path

import attrs
import pytest
from attrs import Factory

from composeui.core.application import ModelApplication
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    table,
)
from composeui.core.study import open_study, save_study
from composeui.core.view import ButtonView, MainView, TableView, child, define_view


@attrs.define
class Run:
    id: int
    radius: float


class Runs(SqliteTable):
    create = "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL);"

    def add(self, radius: float) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run(radius) VALUES (?)", (radius,))

    def all(self) -> list[Run]:
        return self.fetch(Run, "SELECT * FROM run ORDER BY id")


class PipeDatabase(SqliteDatabase):
    runs = table(Runs)


class PipeModel(DatabaseModel):
    study = per_session(PipeDatabase)


@define_view
class PipeMainView(MainView):
    extension = ".pipe"

    add: ButtonView = child(ButtonView, text="Add")
    runs: TableView = child(TableView, headers=["Radius"])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add)

    def _add(self, *, model: PipeModel) -> None:
        model.study.runs.add(0.5)

    def connect_model(self, model: PipeModel) -> None:
        model.study.runs.changed.connect(self._show_runs, now=True)

    def _show_runs(self, *, model: PipeModel) -> None:
        self.runs.rows = [[f"{run.radius:g}"] for run in model.study.runs.all()]


App = ModelApplication[PipeMainView, PipeModel]


def _app() -> App:
    return App(
        build_main_view=PipeMainView,
        build_model=PipeModel,
        setup_model=PipeMainView.connect_model,
    )


@pytest.fixture
def app() -> Iterator[App]:
    app = _app()
    yield app
    app.model.close()  # deletes the model's scratch copy of the database


def test_add_shows_the_new_run(app: App) -> None:
    app.main_view.add.clicked.emit()

    assert app.main_view.runs.rows == [["0.5"]]


def test_a_study_keeps_the_runs(app: App, tmp_path: Path) -> None:
    app.main_view.add.clicked.emit()
    save_study(app.main_view, app.model, tmp_path / "runs.pipe")

    other = _app()
    try:
        open_study(other.main_view, other.model, tmp_path / "runs.pipe")
        assert other.main_view.runs.rows == [["0.5"]]
    finally:
        other.model.close()
```

- **Close the model.** `model.close()` deletes the scratch copy of its database. Close it in
  the fixture, after the `yield`, so a failed test closes it too.
- **Save and open a study.** `save_study` and `open_study` from `composeui.core.study` save
  and open the views and the model's data together, as the File menu does. For an app
  without a model, `main_view.save_state(path)` and `main_view.load_state(path)` do the
  same.
- **One model per test.** Each test builds its own app. So the tests also run in parallel,
  for example with pytest-xdist.

## Test on a backend

Test on a backend only what the backend does: the widget that it shows, a key that the
user presses, a page that the server sends. The tests of ComposeUI do this, and show how:

- **Qt:** [pytest-qt](https://pytest-qt.readthedocs.io/)'s `qtbot`, in
  [`tests/qtcore/`](../../tests/qtcore/). Set `QT_QPA_PLATFORM=offscreen` to run them
  without a display.
- **Textual:** `App.run_test()` and its pilot, in
  [`tests/textualcore/`](../../tests/textualcore/).
- **The web:** Starlette's `TestClient`, in [`tests/webcore/`](../../tests/webcore/). It needs
  `httpx2`, or `httpx` before Python 3.11. Build the app with `WebApplication`, which serves
  the main view, and give the client an address of the computer. The server refuses the
  client's own name, `testserver`, unless the app allows it (see
  [Serve the app to other users](running-the-app.md#serve-the-app-to-other-users)).

  ```python
  from starlette.testclient import TestClient

  from composeui.core.view import LabelView, MainView, child, define_view
  from composeui.webcore.webapplication import WebApplication


  @define_view
  class HelloMainView(MainView):
      greeting: LabelView = child(LabelView, text="Hello")


  def test_the_page_shows_the_greeting() -> None:
      app = WebApplication(build_main_view=HelloMainView)
      with TestClient(app.create_starlette_app(), base_url="http://127.0.0.1") as client:
          page = client.get("/")
      assert page.status_code == 200
      assert "Hello" in page.text
  ```

Each of these folders has a module per family of views, such as `test_tables.py` for the
tables.

The tests of the example apps, such as
[`tests/test_pipesweep.py`](../../tests/test_pipesweep.py), test the views as this page does.
