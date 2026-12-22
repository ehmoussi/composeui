# Development

This page covers how to set up the repository, check a change, and publish a release.

## Setup

ComposeUI uses [uv](https://docs.astral.sh/uv/) and Python 3.9 or later. `.python-version`
pins 3.9. Install every backend, because the tests cover Qt, Textual, and the web:

```bash
uv sync --group dev --all-extras   # extras: pyside6, tui (Textual), web (Starlette), report, mesh, vtk, terminal-images, reload
```

Always run the tools through `uv run` or the `make` targets, never a global Python. For
Textual's console (`textual console`), add `--group textual-dev`. It is not in `dev`: it
installs Textual, which the tests without extras must not find.

Run `make hooks` once in a clone. It sets git's `core.hooksPath` to `.githooks/`, whose hooks
check a commit's branch and message against the rules of `AGENTS.md` ("Commits").

## Commands

```bash
make lint          # ruff format + ruff check --fix
make mypy          # mypy on composeui, examples and tests, Qt binding resolved to PySide6
make typecheck     # mypy on source + tests; Pyright, Pyrefly and ty on tests
make pyright pyrefly ty  # individual test checkers
make type-coverage # each `Any` and ignore that Pyrefly finds in src/, before a release
make test          # pytest in parallel, with coverage (browser tests excluded)
make slow-test     # the tests three times, one side of their races late each time
make mesh-test     # the mesh view's tests with VTK, on a display (not offscreen)
make hooks         # git's hooks of .githooks/ in this clone
make browser-test  # the web backend in headless Chromium (tests/test_browser.py, Playwright)
make translations  # each app's catalogs against the text it translates
make js-check      # the page's scripts against their JSDoc types (TypeScript's compiler)
make specs         # the TLA+ specs of specs/, and the code's runs against them, in everystate
make check         # lint + mypy + translations + js-check
make all           # clean + check + test
make css           # rebuild webcore/static/app.css after changing classes in webcore
make web-deps      # download htmx, uPlot, Cally, deck.gl and vtk.js at pinned versions (commit them)
make docs          # build the documentation site into docs/_build/html
make screenshots   # the screenshots of the examples guide, on every backend
make widget-screenshots  # the screenshots of the widget catalog, on each supported backend
```

On Windows without `make`, use the matching targets in `make.ps1`. To run the same checks as
the Windows job in CI, run `.\make.ps1 translations test`. The Linux `check` job runs
`make mypy`. The `browser` job runs `make js-check`. Locally, `make check` includes both.

In PowerShell, pass `EXAMPLES` as `-Examples pipeform, batman`, `TAILWIND_PLATFORM` as
`-TailwindPlatform`, `TSC_PLATFORM` as `-TscPlatform`, `EVERYSTATE_PLATFORM` as
`-EverystatePlatform`, `PYTEST_WORKERS` as `-Workers`, and `SLOW_TESTS` as `-SlowTests`.
When you change a target in the `Makefile`, change it in `make.ps1` too:
`tests/test_code_rules.py` checks that both have the same targets and translated apps.

`make mypy` checks source, examples, and tests together. It installs the `browser` group and
all extras so every test import resolves; Chromium is not needed. The other checker targets
also install the `typecheck` group. Use an individual target to run one checker, or
run `make typecheck` to run all four.

The `browser` group includes Playwright. The locked version of its `greenlet` dependency
has no prebuilt wheel for Python 3.9 on Windows x64. To install that group on this platform,
use Python 3.13, as the browser job does, or use a C++20 compiler to build `greenlet`.

Run the examples with `uv run python -m examples.pipeform --backend qt`, or `textual`, or
`web`, or `uv run python -m examples.heatsink.monitor` (Textual).

## Tests

Every behavior change needs a test in `tests/`.

### Where a test goes

A test's place says which code it protects. Some places have rules of their own.

- Backend tests exercise real rendered widgets: `qtbot` for Qt, `App.run_test()` for
  Textual, and the Starlette test client for the web. It runs on `httpx2`, or on `httpx`
  before Python 3.11, as `httpx2` needs 3.11.
- A backend's tests are in `tests/qtcore/`, `tests/textualcore/` or `tests/webcore/`, a
  module per family of `_renderers/` or per other module, such as `test_session.py`. A
  folder's `support.py` holds the helpers that several of its modules use, and its
  `conftest.py` the fixtures.
- A rule that every backend follows, such as "a field reports the user's text, not the text
  code sets", is tested once in `tests/contracts/`, a module per family. Its `driver`
  fixture runs each test on each backend, through a driver per backend that works the real
  widgets. A rule that one backend alone can break, such as an order of a toolkit's events,
  stays in that backend's folder.
- The rule that a view's signals report the user's changes only is moving into
  `tests/contracts/`, a family at a time. Families moved: inputs, controls, choices. For a view
  in a moved family, test the rule there, not in each backend's folder.
- A test of an optional backend skips without its extra: `pytest.importorskip(...)` on a
  module that only the extra installs, or `collect_ignore_glob` in `tests/conftest.py` for a
  folder, as for `tests/qtcore/`. The `without-extras` CI job checks it.
- What only a browser shows, such as the page's scripts and htmx swaps, goes in
  `tests/test_browser.py`, marked `browser`. These tests need the `browser` group and
  Chromium. Install Chromium once with `uv run --group browser playwright install chromium`,
  then run `make browser-test`.
- A new web route that acts, such as a post or a poll, gets a row in `_ACTING` of
  `tests/webcore/test_routes.py`: a fake browser follows its answer, as htmx does, and checks
  that the page shows what the app's code changed (a view, the page, the language). A route
  that only reads gets its reason in `_READING`. A test fails on a route in neither.
- Preserve the browser tests' `_no_browser_error` guard. It checks every page in each context
  for unhandled JavaScript errors and unexpected Content Security Policy (CSP) violations,
  even when visible assertions pass. An expected exception needs a narrow, explained
  allowance in its test, not a disabled guard.

### Run the tests

The `make` targets set what each kind of test needs.

- `make test` runs the tests in parallel, a worker per CPU (pytest-xdist). So a test must
  not depend on the state or the order of another. `pytest` without `-n` runs them one
  after another. On a machine that runs out of memory with a worker per CPU, set fewer, such
  as `make test PYTEST_WORKERS=8`.
- Qt tests in a headless environment (CI, WSL) need `QT_QPA_PLATFORM=offscreen`.
  `make test` sets it. To run one file or test:

  ```bash
  QT_QPA_PLATFORM=offscreen uv run pytest tests/qtcore/test_choices.py -k combobox
  ```

- `make test` runs Qt offscreen, which has no OpenGL widget for VTK: it leaves out the mesh
  view's VTK renderer, `qtcore/meshrenderer.py` and `qtcore/widgets/qmesh.py`. `make mesh-test`
  runs its tests in a window and measures them, on a display: on Linux, X or Wayland, or Xvfb,
  with Mesa's software OpenGL. CI's `mesh` job runs it on Linux, Windows and macOS, for a
  change of the mesh view, its tests or its dependencies, and for each push to `main`.
- `make slow-test` runs the tests as a slow runner does, three times: with the test's own
  steps late, with every thread late, and with every Textual timer late (`--slow-runner`,
  `tests/slow_runner.py`). A test that waits by chance fails there each time, on any machine.
  Run it on a test that you add or change: `make slow-test SLOW_TESTS=tests/<module>.py`.
  It doesn't slow Qt's own timers.
- A test that runs 5 minutes has hung: pytest prints the stack of each of its threads
  (`faulthandler_timeout` in `pyproject.toml`), which names the test and the wait that holds it.
  CI stops the Windows and macOS jobs after 30 minutes: their log shows the stack.
- `tests/conftest.py` turns off automatic garbage collection, and collects on the main thread
  after each test. PySide can crash when a job's thread collects a main view that a test dropped.

### Tests of threads and timers

A test that waits by chance passes on a fast machine and fails on a slow one.
`make slow-test` finds it (see [Run the tests](#run-the-tests)).

- A test that reads what a worker thread or a job does waits for that work, not for a fixed
  number of pauses. After a Textual file action (Open, Save, Save As, `PickFileAction`),
  call `await app.workers.wait_for_complete()`. For a job, call `main_view.jobs.wait()`. On
  Qt, use `qtbot.waitUntil(...)`. On the web, read the views only after a request that follows
  the job's result (`GET /_composeui/jobs`). The job's thread sets a flag such as `has_result`
  under the session's lock, before its reactive methods fill the views. A fixed wait passes on a
  fast machine and fails on a slow CI runner, such as Windows with Python 3.9.
- Concurrency coverage must not depend on scheduling. Explicitly arrange and verify the
  waiting, cancellation, or cleanup state that a test protects. Do not rely on incidental
  execution, elapsed time, or a fixed number of event-loop turns. Required coverage must
  remain exercised on platforms where other tests are skipped.
- Don't wait for a value that later work replaces, such as a repeating task's result or a
  progress report: hold that work with an event until the test has read the value. On
  Textual, wait for what a timer or a thread makes with `_wait_until`, and click a button
  that may not take a click yet with `_click_laid_out` (`tests/textualcore/support.py`).
- Fix a flaky test from a failure that you cause. Stretch the timer or delay the work that the
  test races, show that the test then fails each time, and show that the fix passes in the
  same condition. A fix of a guessed cause lets the failure come back. Toolkits have timers
  too: a Textual `Button` ignores a click for 0.2 s after a press.

### Growth and property-based tests

A growth test checks how the time of some work grows with its size. A property-based test checks a
rule for many inputs.

- A change that makes work grow more slowly with its size gets a test of `growth`
  (`tests/growth.py`) when the old cost is a clear part of what the user waits for, at the
  sizes that apps reach. A smaller gain gets its measurement in the pull request, not a
  test. `growth` times the work at a size and at 4 times the size, in turn, and
  gives the ratio, which doesn't depend on the machine: about 4 for work that grows with its
  size, about 16 for work that grows with its square. For work that must not grow, time it
  at 16 times the size (`factor=16`). Never compare a time with a fixed limit: a slow CI
  runner fails it. The other tests' workers disturb a short run less often than a long one:
  `growth` makes the runs of both sizes about as long, and at least 50 ms, and gives the
  median of the ratios of 7 pairs of runs.
- A property-based test, with [Hypothesis](https://hypothesis.readthedocs.io/), checks a
  rule for many inputs that Hypothesis makes. Use one when two implementations must agree,
  such as `SqliteSource` or `DataFrameSource` and `ListSource`. Use one also for a rule of
  a pure function, such as a date read back as it was shown. Do not use one for rendered
  widgets or the browser: they are too slow for many inputs.
  - Make the inputs from a small set of values, so that cells are often equal, or equal
    except for their case. Wide random values rarely make the input that fails.
  - Add each input that found a bug with `@example(...)`, so that each run tries it.
  - Discard an input (`reject()`) only for the reason that the test expects, never for
    another error.
  - Break the code that the property checks, and make sure that the test fails. Then
    restore the code.
  - `tests/conftest.py` removes the time limit of each input. On CI (`CI` set),
    Hypothesis's `ci` profile tries the same inputs on each run, so a pull request fails
    for its own change only. A local run makes new inputs on each run.

### Coverage

Every line and branch of the package has a test, or says why it has none.

- `make test` fails when the coverage of lines and branches is below 100% (`fail_under` in
  `pyproject.toml`). Coverage also counts the child processes that the reload tests start.
  Add a test with each new line. When no test can reach a line, mark it
  `# pragma: no cover` and say why in a comment.
- A line that only POSIX runs, such as the kill of a process that ignores its
  termination, gets a `# posix only` comment. On Windows, `make.ps1` sets
  `COMPOSEUI_POSIX_ONLY`, and coverage leaves these lines out.
- A line that only Windows runs, such as the threads that read a process's output, gets a
  `# windows only` comment. On Linux and macOS, the `Makefile` sets
  `COMPOSEUI_WINDOWS_ONLY`, and coverage leaves these lines out.

### TLA+ specs

A model checker finds an order of events that no test tries.

- `specs/` holds TLA+ specs: models of a design that several threads share, such as `Task`'s repeats
  in `core/jobs.py` (`RepeatingTasks.tla`), or of a state that events reach in any order, such as
  the web's Log out in `webcore/routes.py` and `webcore/session.py` (`LogOut.tla`). A spec's `.cfg`
  file names the properties to check. `make specs` checks each spec with everystate, a TLA+ model
  checker without Java, in every state that the spec can reach (`specs/check_specs.py`).
- A spec's `.cfg` also records what checking it finds, in a comment:
  `\* checked: N distinct states, depth D`. `make specs` fails when the checker finds other
  numbers. Change the line with the spec. A checker that misses states would pass a broken spec:
  the numbers show it.
- Then `make specs` records runs of the real code, and checks that the spec allows each run
  (`everystate conform`). `specs/log_out_traces.py` drives the web's Log out with Starlette's test
  client, and logs the session's state after each request with the spec's variable names. A run
  that the spec doesn't allow means that the spec no longer describes the code, which model
  checking alone can't see. When the spec's variables change, or the code that the recorder
  reads, change the recorder too.
- `make specs` downloads everystate once into `specs/vendor/`, which is not committed, its
  platform in the name. It checks the archive's SHA-256 against the one in the `Makefile` and
  `make.ps1`. When you change `EVERYSTATE_VERSION`, change the SHA-256 of each platform in both
  files. CI then checks the specs with TLC too, TLA+'s first model checker: it must find the same
  numbers.

## Translations

`make translations` runs `composeui translations` on each app in `TRANSLATED_MAIN_VIEWS` of the
`Makefile`, with `--strict`: an unused entry fails too. `make.ps1` has the same list in
`$TranslatedMainViews`. When you translate a new app, add its main view to both. See
[Checking the catalogs](../user-guide/translation.md#checking-the-catalogs).

## Styles of the web backend

`webcore/static/app.css` is built from `css/` with Tailwind and daisyUI. When you change
the classes used in `webcore`, run `make css`, and commit the built file. `make css`
downloads the Tailwind CLI and the daisyUI files once, into `css/vendor/`, which is not
committed. It needs no Node or npm. It checks the SHA-256 of each file against the one in the
`Makefile` and `make.ps1`, and fails when they differ. When you change `TAILWIND_VERSION` or
`DAISYUI_VERSION`, change the SHA-256 values in both files, and delete `css/vendor/`. A new
daisyUI version also needs `make web-deps`, which downloads its license.

The page's scripts are committed in `webcore/static/`: htmx, uPlot, Cally, deck.gl, and
vtk.js. uPlot's stylesheet, `css/uPlot.min.css`, is committed too. The package then needs no
download, and the page works offline. `make web-deps` downloads these files from npm at the
versions in the `Makefile`, and checks their SHA-256. It adds Cally's license to `cally.js`
as a comment. It patches htmx's out-of-band swaps with `HTMX_OOB_PATCH` (see
[Requests and updates](web-backend.md#requests-and-updates)), and checks the SHA-256 of the
patched file. It removes the block at the start of vtk.js's file that adds a `<style>` element,
which the page's policy refuses (see [The mesh view](web-backend.md#the-mesh-view)), and checks
the SHA-256 of the result too.
It keeps the licenses of deck.gl, vtk.js and uPlot beside their scripts, in `deckgl.LICENSE`,
`vtk.LICENSE` and `uPlot.LICENSE`, and daisyUI's beside `app.css`, in `daisyui.LICENSE`.
ComposeUI's font, Hanken Grotesk (SIL Open Font License), is committed too, cut to its Latin
letters: for the web, one variable file of every weight, `webcore/static/hanken-grotesk.woff2`,
with its license in `hanken-grotesk.LICENSE`; for Qt, a file per weight in `composeui/fonts/`, as
Qt takes a single weight of a variable file. They come from Google Fonts' variable file,
`ofl/hankengrotesk/HankenGrotesk[wght].ttf` of the `google/fonts` repository (SHA-256
`813b3f8fa0965405669a89b38e51bbefd95eef6b8e20d1cb2d8c10cce062662f`), cut with fontTools:

```bash
LATIN=U+0000-00FF,U+0100-017F,U+0192,U+0218-021B,U+02BB-02BC,U+02C6,U+02DA,U+02DC
LATIN=$LATIN,U+0300-0304,U+0308,U+030A,U+030C,U+0327,U+2000-206F,U+2070-209F,U+20AC
LATIN=$LATIN,U+2122,U+2190-2199,U+2212,U+2215,U+2248,U+2260,U+2264,U+2265,U+2026
CUT="pyftsubset HankenGrotesk[wght].ttf --unicodes=$LATIN"
CUT="$CUT --layout-features=kern,liga,calt,tnum,lnum,case,ccmp,locl,mark,mkmk"
uvx --from 'fonttools[woff]' $CUT --flavor=woff2 --output-file=hanken-grotesk.woff2
uvx --from 'fonttools[woff]' $CUT --output-file=latin.ttf
uvx --from fonttools fonttools varLib.instancer latin.ttf wght=600 --update-name-table \
  -o HankenGrotesk-SemiBold.ttf
```

The last line makes one weight: run it for 400 (`Regular`), 500 (`Medium`), 600 and 700
(`Bold`). A new `hanken-grotesk.woff2` changes its digest, which `css/app.css` names in its
`@font-face`: a test fails until the two agree.

`make js-check` downloads TypeScript's compiler once into `js/vendor/`, which is not
committed, as `make css` does Tailwind. It checks the archive's SHA-256 against the one in the
`Makefile` and `make.ps1`. When you change `TSC_VERSION`, change the SHA-256 values in both
files, and delete `js/vendor/`.

`make web-deps` also downloads the declarations of htmx and uPlot into `js/`, for
`make js-check`. They don't go in the package. To update one of them:

1. Change its version and its SHA-256 in the `Makefile` and in `make.ps1`. For htmx and vtk.js,
   also change the SHA-256 of the patched or stripped file (`HTMX_PATCHED_SHA256` and
   `VTKJS_STRIPPED_SHA256`, `$HtmxPatchedSha256` and `$VtkjsStrippedSha256`). For htmx, check
   that the patch (`HTMX_OOB_PATCH`, `$HtmxOobSwapped` and `$HtmxOobPatched`) still matches the
   new file. A patch that matches nothing leaves the file as it is, and only its SHA-256 then
   fails.
2. Change its version in the comments of `webcore/page.py`.
3. Run `make web-deps css`, then the tests, and commit the files.

## Code style

- `ruff` lints with `select = ["ALL"]` and a line length of 100. `pyproject.toml` has the
  ignore list. Fix lint properly rather than adding `noqa`. A justified one says why, e.g.
  `# noqa: SLF001 (shared task lifecycle)`, or in a comment above it.
- `tests/test_code_rules.py` and `tests/test_docs.py` check the rules of this section and of
  "Architecture" that a script can. Make a new such rule a test, and keep its sentence here
  for its intent.
- `mypy` must pass in strict mode, with the extra checks in `pyproject.toml`. Fully
  type-annotate new code: the package ships `py.typed`. Mark each method that
  overrides a base class's method with `@override` from `typing_extensions`, below
  `@property` when the method has one.
- Every Python module starts with `from __future__ import annotations`, after its
  docstring. Ruff enforces it (`required-imports`, rule I002), and `make lint` adds it to a
  new file. The annotations are then strings:
  - Do not quote them.
  - Define views at module level, where `attrs` resolves their field types. A test may
    define one in its function to use its `tmp_path`, typing fields with the module's
    names only.
  - Give a `cattrs` hook its type explicitly, with
    `CONVERTER.register_structure_hook(cls, func)`, not as a bare decorator, which reads
    the annotation.
  - Import the type of a view field at run time, not under `TYPE_CHECKING`, in the module
    that defines the view: `attrs` resolves it there. Ruff checks it:
    `runtime-evaluated-decorators` lists `define_view` and `attrs.frozen`. A module of
    `core/_views/` that `main.py` imports cannot name `MainView` in a field. Only `base.py`
    has it, which `main.py` gives it (see
    [Views and renderers](architecture.md#views-and-renderers)).
- Stay compatible with Python 3.9. In the annotations that `attrs` and `cattrs` evaluate at
  runtime, such as view fields, use `Optional[...]` and `Union[...]`, not `X | Y`.
- Make an invalid state impossible to write, and test only what a type cannot see. A test
  checks the cases that it builds, but mypy refuses the bad value everywhere:
  - **A decision on an enum of `composeui.core` names each value, then calls
    `assert_never`** from `typing_extensions`. Do not use a `dict` of its values, such as a
    renderer's table of each `ButtonVariant` or `Align`, or a module's group of some values,
    such as `_DRAWN_KINDS`. mypy does not check that a `dict` has every key, so a value added
    to the view raises `KeyError` at run time in the backend that no one updated. A group
    leaves the new value out and says nothing. Python 3.9 has no `match`: write one
    `if value is X:` per value. Coverage skips the `assert_never` line. A sequence whose order
    is what it says, such as the order to parse in, is not a group: the test lists it apart.
    `tests/test_code_rules.py` refuses a new table or group and lists those of today. When you
    change a module that has one, propose to convert it.
  - **Prefer one field for fields that are set together:** one `Optional` class whose fields
    are required, not two `Optional` fields that must agree.
  - **Prefer other classes for kinds with other fields,** not one class with `Optional`
    fields. When the caller handles each kind apart, return them apart, so that it needs no
    `isinstance`.

  When code that you change breaks the second or third form, say so and propose the change.
  A type change to a public class changes the API: weigh it, say so in its commit, and mark its
  changelog line `**Breaking:**`. A type sees one process and one language. The browser's
  JavaScript, the order of events between the main thread and a job, and the life of a widget
  still need their tests.
- In `qtcore`, import Qt from `qtpy`, never from `PySide6` or `PyQt*`.
- In a Qt renderer, connect a widget's signal to a method of the renderer with
  `self._connect(widget.toggled, self._update_checked)`, and to a view's signal with
  `self._relay(self._view.toggled, widget.toggled)`. Both helpers build a `QtSlot`
  (`qtcore/qtslot.py`): a `QObject` child of the widget, which PySide connects as a Qt slot.
  PySide searches its whole table of other connections, such as to a lambda, each time a
  sender is deleted: keep those for a widget that a page has few of, such as a table. Each
  `QtSlot` takes time to make, so pass all the
  methods of one signal to one `_connect`, in order:
  `self._connect(widget.toggled, self._update_checked, self._view.toggled.call_callbacks)`.
  A widget's own slots are methods of a `QObject`, and need no `QtSlot`.
- A view's signals report the user's changes only, so a renderer shows a value set by code
  without the widget reporting it. Qt blocks the widget's signals in `refresh_attribute`, but
  not the signals of a child widget, such as the line edit of a date field. Textual sets the
  value under `prevent(...)` through a method of the widget, such as `ComposeInput.set_value`.
- Set a view's field without its hooks with `set_value` (`core/reactivity.py`) only, never with
  `object.__setattr__` or the view's `__dict__`: a write that `watch_writes` doesn't hear leaves a
  saved [study](../user-guide/core-concepts.md#studies) with unsaved changes after a callback that
  isn't the user's.
- In `webcore`, build HTML with `Html(template).format(...)` from `webcore/markup.py`, which
  escapes every value that is not `Markup` itself, never with an f-string. `Html` is a
  `Markup` that reads each template once: `Markup(template).format` reads it again at each
  call.
- In `webcore`, a request that acts finds the widget it names with `WebSession._acting`,
  which refuses one that the page doesn't let act (disabled or hidden), and a request that
  only reads with `_widget`. No other code looks up `renderers` by id
  (`tests/test_code_rules.py`).
- The page's scripts in `webcore/static/` are classic scripts with JSDoc types, each one
  closure that shares only `window.ComposeUI`. Put a feature's
  code in the script of its domain (`page.js`, `tables.js`, `charts.js`, `maps.js`).
  `make js-check` must pass: type what you add, with a JSDoc cast rather than a runtime check
  that changes what the code does.
- Put imports that only typing needs under `if TYPE_CHECKING:`.
- Before you change code that holds state over time, write down its states and events, and what
  each event does in each state. The `state-machines` skill gives the method. It applies to jobs,
  threads and timers, `SqliteDatabase` locking, web sessions and post order, `page.js` loaders and
  swaps, reload, dialogs and screens, or a file being replaced.
- Before you change code whose cost grows with the data or the events, read the `performance`
  skill: work per row, point or session, per keystroke, mouse move or poll, a renderer's
  refresh, a query, an import at startup, or data kept in memory. It says where the cost
  comes from, how to measure a speed-up before you keep it, and how to test it.
- When you change code that a TLA+ spec of `specs/` models, change the spec in the same
  commit and run `make specs` (see [TLA+ specs](#tla-specs)). For a design that is not settled yet,
  you can write the spec before the code: the model checker finds a bad order of events sooner. A
  new spec adds the module it models to the file filter of the `specs` job in `ci.yml`.
- The `__all__` of each module of `composeui.core` is its public API. The API reference
  shows only these names, and `tests/test_docs.py` checks that the docs and the examples
  import no other name. Add a name that apps use to `__all__`. The other names, also those
  that the backends import, can change in any release. `composeui/__init__.py` gives the
  names of the modules that apps use, for `import composeui as cui`: add a new such module
  there too (`tests/test_package.py`). The user guide, the widget pages and the pages
  of Deploying write `cui.<name>`.
- The docs and new example apps declare a child view with `child(PipeForm)`, or
  `attrs.field(default=child(PipeForm), metadata=...)`, never with `Factory` or `factory=`, so
  that a reader learns one way. Keep `Factory` for a field that is not a view, such as a signal or
  a list. `tests/test_docs.py` checks the docs.
- Match the comment density of the code around: brief docstrings, and comments that explain
  why.

## Documentation site

`make docs` builds the documentation site with Sphinx and MyST into `docs/_build/html`. The site
holds the guides, the pages and the catalog of the widgets, and an API reference. Install the `docs`
group and every extra first, because the API reference imports the application module of each
backend:

```bash
uv sync --group dev --group docs --all-extras
```

- **The guides stay Markdown.** MyST builds the Markdown pages in `docs/` and its guide
  directories. A link from a guide to a file outside `docs/`, such as `../src/examples/pipeform.py`,
  goes to that file on GitHub (`docs/conf.py`).
- **The user and technical guides have one page per topic.** The first page of each guide lists its
  pages and their sections. Its `toctree` orders the pages. Add a new page to both lists.
  `docs/widgets.md` lists the pages of `docs/widgets/`, and `docs/deploying.md` those of
  `docs/deploying/`, without their sections.
- **A page that moves keeps its old address.** `docs/_ext/movedpages.py` writes a page at each old
  address, which sends the reader to the new one, at the same section. Add a published page that you
  move or rename.
- **The API reference is built from the docstrings.** Each page in `docs/api/` runs
  `automodule` in an `{eval-rst}` block, because autodoc writes reStructuredText. In a
  docstring, single backticks link to the name they hold. When you add a module to
  `composeui.core`, add its page and its entry in `docs/api/index.md`.
- **The widget catalog is built from the views.** The `widget-catalog` directive
  (`docs/_ext/widgetcatalog.py`) lists each view of the modules of `core/_views/` that has a
  `_renderer_key`, by module, with the first paragraph of its docstring. Each backend column
  shows a screenshot for a renderer in its `RENDERERS`. A new widget or backend is in the catalog
  without a change to `docs/widgets.md`. The "How to use it" link of each view comes from
  `docs/_ext/widgetguide.py`: add a new view there, with the section that explains it.
- **A warning fails the build**, as a broken link or a docstring that autodoc cannot read.
- **The links to the site by its address are checked in the built site.** The README, the
  changelog, `llms.txt`, the users' skill, and some guides link to the site by its address. At
  the end of the build of `main`, `docs/_ext/sitelinks.py` checks that each link reaches a
  built page, and the `id` of its anchor in that page. The built ids, not GitHub's, count: a
  heading with an apostrophe, such as "row's", gives `row-s`.
- **`tests/test_docs.py` checks examples and navigation:** that the examples import only public
  names and run, that a result shown in a comment matches the value of its line, that the
  contents lists follow the pages, that the README's links to the repository's files have a
  target, and the Markdown's form. Read its tests for the full list. `tests/test_llms_txt.py`
  checks that `llms.txt` links to each page and names each module of the API reference.
- **The screenshots of the examples are taken by a script.** `make screenshots` runs
  `docs/screenshots.py`, which writes `docs/images/<example>-<backend>.png` for Qt,
  Textual, and the web, in the light theme. The script sets each example up first, for
  example by filling in its form or running its job, so every backend shows the same
  state. It needs the `browser` group and Chromium, as `make browser-test` does. When an
  example changes what it shows, update its setup in the script, run
  `make screenshots EXAMPLES=<example>`, and commit the images. The script also takes
  `docs/images/quickstart-web.png` for the README. It runs the code of the README's
  quickstart, so run `make screenshots EXAMPLES=quickstart` when the quickstart changes.

- **The widget catalog uses the same script.** Run `make widget-screenshots` to generate the
  images in `docs/images/widgets/`. To capture specific views or form rows, pass their class
  names, for example `make widget-screenshots WIDGETS="ButtonView FormInputView"`. On Windows,
  use `.\make.ps1 widget-screenshots -Widgets ButtonView, FormInputView`. The Qt `MeshView`
  capture needs a display with OpenGL. The samples come from the cards of the
  [widget gallery](../examples-guide.md#widget-gallery) (`src/examples/gallery.py`):
  `docs/widget_previews.py` puts each in a window of its own. A view of the window, such as a
  menu, has its sample in `_samples` of `docs/widget_previews.py` instead. A new view gets its
  card in the gallery, whose tests fail without it. Commit the generated images with the catalog
  change.

- **The user guide and the widget pages also show their Python examples.** Run
  `uv run --group browser python docs/guide_screenshots.py` to capture them in
  `docs/images/guide/`. Pass names such as `searchable-choice` to capture specific examples.
  The script reads the Python snippets from the guide and supplies any sample data they need.
  Use the catalog images for comparisons that do not accompany a code example.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and every push to `main`. It runs
the lint, `make mypy`, `make translations`, and `make test` on Python 3.9 to 3.14, and
`make js-check`, `make browser-test` and `make docs` on Python 3.13. On Windows, it runs
`.\make.ps1 translations test`, and on macOS `make translations test`, on Python 3.9 and
3.14. The `without-extras` job runs the tests on Python 3.9 without any extra, as an app with
one backend installs ComposeUI. The `specs` job runs `make specs`. It runs only for a change of
`specs/`, the modules that the specs model, the `Makefile` or `ci.yml`. When the pull request
changes `EVERYSTATE_VERSION` or its SHA-256, the job also checks the specs with TLC, on the
runner's Java. When it runs, the "Required checks" job needs it to pass. Run `make check test`
before you commit.

On a pull request, the `repeat` job runs each test module that the pull request adds or
changes on Windows with Python 3.9, the slowest runner. It runs each module 20 times, and
fewer when many modules change, down to 3 times. A test that races a timer or another thread
can pass one run by chance. Repeated, it fails there before it reaches `main`. The job leaves
out `tests/test_browser.py`, and runs only when a test module changes. The `slow` job runs the
same modules with `make slow-test`, on Linux with Python 3.9: there, such a test fails each
time, without luck. The "Required checks" job needs both to pass when they run.

The existing mypy matrix checks source, examples, and tests together. Separate jobs run
`make pyright`, `make pyrefly`, and `make ty` on tests on Python 3.9, matching their
configuration. Failures in these jobs fail the workflow. Run `make typecheck` locally to
run all four type checkers.

`.github/workflows/pull-request.yml` runs on each pull request. It runs `.githooks/` on its
branch and on each of its commits, and refuses a fix-up commit.

A change of the documentation and the benchmarks' results only, in `docs/`, the Markdown files
and `benchmarks/results/`, runs only the `docs` job. That job also lints the Python files of
`docs/` and runs `tests/test_docs.py`.

On a push to `main` or a `v*` tag, the `pages` job publishes two versions to GitHub Pages.
Current `main` is at https://ehmoussi.github.io/composeui/. The latest release is at
https://ehmoussi.github.io/composeui/stable/. The sidebar dropdown selects either version.
A pull request builds both versions without publishing them.

The docs job selects the highest version tag that matches `v[0-9]*`. It builds that tag's
guides, widget pages, and API reference in a separate environment. Only `docs/conf.py`,
the sidebar templates, and the version selector's CSS and JavaScript come from the current site.
`COMPOSEUI_DOCS_REF` sets the version label, repository links, and canonical URL.
`COMPOSEUI_DOCS_LATEST_TAG` sets the release option. Without it, the build uses the highest
local version tag. A local `make docs` build defaults to `main`. Each version generates its
own `sitemap.xml` with its published URLs. Switching versions opens that version's home page.

## Release

`.github/workflows/release.yml` publishes the package to PyPI with
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/): PyPI trusts the workflow,
so the repository stores no token.

Once, on [PyPI](https://pypi.org/manage/account/publishing/) and on
[TestPyPI](https://test.pypi.org/manage/account/publishing/), add a publisher for the
project `composeui`: the owner `ehmoussi`, the repository `composeui`, the workflow
`release.yml`, and the environment `pypi` (`testpypi` on TestPyPI). In the repository's
settings, add the two environments.

To release a version, for example 0.3.0:

1. Run `make type-coverage`, and read its list of each `Any` and ignore in `src/`.
   - Fix an `Any` that reaches the callers, such as a function's return.
   - Keep an `Any` for `*args` and `**kwargs` passed on to a toolkit, for JSON data, and in
     an override of a method that its base class declares with `Any`.

   The command has no minimum, and does not fail on its percentages. They count the
   annotations, not how far an `Any` reaches. The command does not list the attributes
   without an annotation, such as `self.low = 0`: the type checkers infer their types.
2. On `main`, give the version's entry in `CHANGELOG.md` its date
   (`## [0.3.0] - 2026-11-20`), and set the `composeui-version` of the agent skill and its
   text to the minor version (`0.3`).
3. Tag `main`'s commit, and push the tag. Name the commit: a pull request's merge makes a new
   commit, so its branch's commit is not in `main`'s history, and a tag on it would leave the
   next development versions counting from the previous tag.

   ```bash
   git fetch origin
   git tag -a v0.3.0 -m v0.3.0 origin/main
   git push origin v0.3.0
   ```
4. In the run of the Release workflow, approve the deployment to `testpypi`, then the one to
   `pypi` (Review deployments). Each environment asks for a reviewer.

The tag's commit must be on `main`: the workflow stops otherwise. It runs the tests again,
then builds the package. Before it publishes, the workflow
checks that the build's version is the tag's, and that `CHANGELOG.md` has a dated entry for
it; the tests check the skill's version. Then it publishes to TestPyPI. On Python 3.9 and
3.13, it installs the version from there with the `web` extra, takes its dependencies from
PyPI, imports each module of `composeui.core` and runs `composeui --help`. Only then does it
publish to PyPI, and create the tag's GitHub release, with the changelog entry as its notes
and the built files. TestPyPI keeps a version that is already there, so a rerun of the tag
does not fail on it. TestPyPI can list a new version late: the install waits up to 20 minutes
for it. If it still fails, rerun the failed jobs.

A manual run of the Release workflow, in the repository's Actions, is a dry run: it stops
after the install from TestPyPI. It publishes a development version of the commit that it
runs on. setuptools-scm numbers it after the last tag, with its next patch version, such as
`0.2.1.dev12` after `v0.2.0`: only the tag gives the release's version.
