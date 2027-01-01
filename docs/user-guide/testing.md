# Testing your app

The views hold the whole state of the UI, so most tests need no backend. A test builds the
app, acts as the user does on the views, and checks their fields. The tests run with
[pytest](https://docs.pytest.org/), and without a window, a terminal, or a browser. These sections
cover views, components, forms, jobs, downloads, and the backends. A service and a model have their
page: [Testing services and models](testing-services-and-models.md).

Install pytest, then run it in the folder of your tests:

```bash
pip install pytest
pytest
```

[Tests on a backend](#test-on-a-backend) need more packages.

## Test the views

Build the app with `cui.Application`, the application of `composeui.core`, which shows no
widget. Then do what the user does, and check the fields:

```python
import composeui as cui


@cui.define_view
class GreetingInputView(cui.InputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.text_edited.connect(self._on_name_changed)

    def _on_name_changed(self, text: str, *, main_view: cui.MainView) -> None:
        main_view.status_bar.show_message(f"Hello, {text}!" if text else "")


@cui.define_view
class HelloMainView(cui.MainView):
    app_title = "Hello ComposeUI"
    extension = ".hello"

    greeting: GreetingInputView = cui.child(GreetingInputView)


def test_the_status_bar_greets_the_name_typed() -> None:
    app = cui.Application(build_main_view=HelloMainView)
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
import composeui as cui


@cui.define_view
class SearchBarHost(cui.MainView):
    search_bar: SearchBar = cui.child(SearchBar)  # the component of "Structure an app"


def test_the_search_bar_says_what_to_search() -> None:
    app = cui.Application(build_main_view=SearchBarHost)
    search_bar = app.main_view.search_bar
    searches = []
    search_bar.searched.connect(lambda query: searches.append(query))

    search_bar.query.text = "steel"
    search_bar.query.text_edited.emit("steel")
    search_bar.search.clicked.emit()

    assert search_bar.search.is_enabled
    assert searches == ["steel"]


def test_two_apps_share_no_state() -> None:
    first = cui.Application(build_main_view=SearchMainView)  # the app of "Structure an app"
    second = cui.Application(build_main_view=SearchMainView)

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

import composeui as cui


@cui.define_view
class NameRow(cui.FormInputView):
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.set_validator(self._check_name, self.text_edited)

    def _check_name(self) -> Optional[str]:
        return "A name is required" if self.text == "" else None


@cui.define_view
class PipeForm(cui.FormView):
    name: NameRow = cui.child(NameRow, label="Name")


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

See [Check a form](forms.md#check-a-form).

## Test the jobs

No event loop runs in a test, so the results of the [jobs](threads.md) wait.
`main_view.jobs.wait()` waits for the jobs, then emits their signals on the test's thread:

```python
import composeui as cui


def count_rows(job: cui.Job[int], count: int) -> int:  # in its thread
    return count


@cui.define_view
class CountMainView(cui.MainView):
    count: cui.ButtonView = cui.child(cui.ButtonView, text="Count")
    result: cui.LabelView = cui.child(cui.LabelView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.count.clicked.connect(self._count)

    def _count(self) -> None:
        job = self.jobs.start(count_rows, 3)
        job.finished.connect(self._show)

    def _show(self, rows: int) -> None:
        self.result.text = f"{rows} rows"


def test_count_shows_the_rows_once_its_job_is_over() -> None:
    app = cui.Application(build_main_view=CountMainView)

    app.main_view.count.clicked.emit()
    app.main_view.jobs.wait()  # the job's signals then emit, on the test's thread

    assert app.main_view.result.text == "3 rows"
```

- **Make the work fast.** Replace a slow computation or a long wait with
  `monkeypatch.setattr`, for example a constant that sets the duration of a step.
- **A task too.** `jobs.wait()` also gives a [loading task](tasks.md#reusable-loading-tasks)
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

## Test a download

Without a backend, the files that the app gives with a [`DownloadView`](../widgets/download.md) or
`main_view.download` stay in `main_view.downloads`, in order. Each is a `DownloadedFile`, with its
`filename`, its `content`, and its `media_type`:

```python
import composeui as cui


@cui.define_view
class ExportMainView(cui.MainView):
    export: cui.DownloadView = cui.child(cui.DownloadView, text="Export", filename="pipes.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self._pipes_csv

    def _pipes_csv(self) -> bytes:
        return b"name,length\nFeed,12.5\n"


def test_export_gives_the_pipes_as_csv() -> None:
    app = cui.Application(build_main_view=ExportMainView)

    app.main_view.export.clicked.emit()

    (file,) = app.main_view.downloads
    assert (file.filename, file.content) == ("pipes.csv", b"name,length\nFeed,12.5\n")
```

With `in_job=True`, call `app.main_view.jobs.wait()` after the click: the file is given once its
job is over.

A [`StreamContent`](../widgets/download.md#large-files) holds no bytes. Give its `write` an
`io.BytesIO`, then read what it wrote: `file.content.write(buffer)`, then `buffer.getvalue()`.

## Test on a backend

Test on a backend only what the backend does: the widget that it shows, a key that the
user presses, a page that the server sends. The tests of ComposeUI do this, and show how:

- **Qt:** [pytest-qt](https://pytest-qt.readthedocs.io/)'s `qtbot`, in
  [`tests/qtcore/`](../../tests/qtcore/). Install it with `pip install pytest-qt`. Set
  `QT_QPA_PLATFORM=offscreen` to run them without a display.
- **Textual:** `App.run_test()` and its pilot, in
  [`tests/textualcore/`](../../tests/textualcore/). These tests are `async`: install
  `pytest-asyncio` with `pip install pytest-asyncio`.
- **The web:** Starlette's `TestClient`, in [`tests/webcore/`](../../tests/webcore/). It needs
  `httpx2` (`pip install httpx2`), or `httpx` before Python 3.11. Build the app with
  `WebApplication`, which serves the main view, and give the client an address of the computer.
  The server refuses the client's own name, `testserver`, unless the app allows it (see
  [What the server refuses](../deploying/serving-the-app.md#what-the-server-refuses)).

  ```python
  from starlette.testclient import TestClient

  import composeui as cui
  from composeui.webcore.webapplication import WebApplication


  @cui.define_view
  class HelloMainView(cui.MainView):
      greeting: cui.LabelView = cui.child(cui.LabelView, text="Hello")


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
[`tests/test_heatsink_study.py`](../../tests/test_heatsink_study.py), test the views as this page
does.

For a widget that you wrote yourself, `composeui.testing` has ready-made tests: see
[Test your widget](../technical-guide/testing-a-widget.md).

## More about testing

These sections of the page have a page of their own:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Testing services and models](testing-services-and-models.md)
  - <a id="test-a-service" name="test-a-service"></a>
    [Test a service](testing-services-and-models.md#test-a-service)
  - <a id="test-with-a-model" name="test-with-a-model"></a>
    [Test with a model](testing-services-and-models.md#test-with-a-model)
