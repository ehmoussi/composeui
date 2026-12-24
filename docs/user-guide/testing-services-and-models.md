# Testing services and models

A service and a model live outside the views, so their tests build the app in another way. These
tests run with pytest, as in [Testing your app](testing.md). The tests of a service wait for its
jobs with [`jobs.wait()`](testing.md#test-the-jobs).

## Test a service

A test has no `run`, so the app's [services](shared-by-sessions.md#services-of-the-app) don't start
by themselves. Build the app in a `with` block: the block starts the services that the app gets as
`services=[...]`, and stops them at its end:

```python
from collections.abc import Iterator

import composeui as cui


class Station:
    def temperature(self) -> float:
        return 21.5


@cui.service
def weather(context: cui.ServiceContext) -> Iterator[Station]:
    yield Station()


def read_temperature(job: cui.Job[float]) -> float:  # in its thread
    return weather.call(job, Station.temperature)


@cui.define_view
class WeatherView(cui.MainView):
    measure: cui.ButtonView = cui.child(cui.ButtonView, text="Measure")
    temperature: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.measure.clicked.connect(self._measure)

    def _measure(self) -> None:
        job = self.jobs.start(read_temperature)
        job.finished.connect(self._show)

    def _show(self, degrees: float) -> None:
        self.temperature.text = f"{degrees} °C"


def test_measure_shows_the_temperature_of_the_station() -> None:
    with cui.Application(build_main_view=WeatherView, services=[weather]) as app:
        app.main_view.measure.clicked.emit()
        app.main_view.jobs.wait()

    assert app.main_view.temperature.text == "21.5 °C"


def test_the_station_gives_a_temperature() -> None:
    main_view = cui.MainView()
    temperatures: list[float] = []
    with cui.running_services(weather):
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
  seconds for the services, then stops the processes that jobs still run, and waits 1 second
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
- **On the web.** The [test client](testing.md#test-on-a-backend) starts the services while it is
  open as a context manager (`with TestClient(...)`). Don't also build the app in a `with` block:
  the server would refuse to start the services a second time. The test client only logs the errors
  of the services.

## Test with a model

Build the app with `ModelApplication`, with the `build_main_view=`, `build_model=`, and
`setup_model=` that you give `run`, by keyword. A fixture builds the app for each test, and
closes the model after it:

```python
from collections.abc import Iterator
from pathlib import Path

import attrs
import pytest

import composeui as cui


@attrs.define
class Run:
    id: int
    radius: float


class Runs(cui.SqliteTable):
    create = "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL);"

    def add(self, radius: float) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run(radius) VALUES (?)", (radius,))

    def all(self) -> list[Run]:
        return self.fetch(Run, "SELECT * FROM run ORDER BY id")


class PipeDatabase(cui.SqliteDatabase):
    runs = cui.table(Runs)


class PipeModel(cui.DatabaseModel):
    study = cui.per_session(PipeDatabase)


@cui.define_view
class PipeMainView(cui.MainView):
    extension = ".pipe"

    add: cui.ButtonView = cui.child(cui.ButtonView, text="Add")
    runs: cui.TableView = cui.child(cui.TableView, headers=["Radius"])

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add)

    def _add(self, *, model: PipeModel) -> None:
        model.study.runs.add(0.5)

    def connect_model(self, model: PipeModel) -> None:
        model.study.runs.changed.connect(self._show_runs, now=True)

    def _show_runs(self, *, model: PipeModel) -> None:
        self.runs.rows = [[f"{run.radius:g}"] for run in model.study.runs.all()]


App = cui.ModelApplication[PipeMainView, PipeModel]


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
    cui.save_study(app.main_view, app.model, tmp_path / "runs.pipe")

    other = _app()
    try:
        cui.open_study(other.main_view, other.model, tmp_path / "runs.pipe")
        assert other.main_view.runs.rows == [["0.5"]]
    finally:
        other.model.close()
```

- **Close the model.** `model.close()` deletes the scratch copy of its database. Close it in
  the fixture, after the `yield`, so a failed test closes it too.
- **Save and open a [study](core-concepts.md#studies).** `save_study` and `open_study` from
  `composeui.core.study` save and open the views and the model's data together, as the File menu
  does. For an app without a model, `main_view.save_state(path)` and `main_view.load_state(path)`
  do the same.
- **One model per test.** Each test builds its own app. So the tests also run in parallel,
  for example with pytest-xdist.
