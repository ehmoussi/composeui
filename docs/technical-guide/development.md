# Development

This page covers how to set up the repository and check a change. The documentation site, the
continuous integration, and releases are in
[Documentation site, CI, and releases](docs-site-ci-and-releases.md).

## Setup

ComposeUI uses [uv](https://docs.astral.sh/uv/) and Python 3.9 or later. `.python-version`
pins 3.9. Install every backend, because the tests cover Qt, Textual, and the web:

```bash
uv sync --group dev --all-extras   # extras: pyside6, tui (Textual), web (Starlette), report, mesh, vtk, terminal-images, reload, testing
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
make js-check      # the web page's and the docs' scripts against their JSDoc types (TypeScript)
make specs         # the TLA+ specs of specs/, and the code's runs against them, in everystate
make check         # lint + mypy + translations + js-check
make all           # clean + check + test
make css           # rebuild webcore/static/app.css after changing css/ or classes in webcore
make web-deps      # download htmx, uPlot, Cally, deck.gl and three.js at pinned versions (commit them)
make docs          # build the documentation site into docs/_build/html
make screenshots   # the screenshots of the examples guide, on every backend
make widget-screenshots  # the screenshots of the widget catalog, on each supported backend
```

On Windows without `make`, use the matching targets in `make.ps1`. To run the same checks as
the Windows job in CI, run `.\make.ps1 translations test`. The Linux `check` job runs
`make mypy`. The `browser` job runs `make js-check`. Locally, `make check` includes both.

In PowerShell, pass `EXAMPLES` as `-Examples gallery, velib`, `TAILWIND_PLATFORM` as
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

Run the examples with `uv run python -m examples.gallery --backend qt`, or `textual`, or
`web`, or `uv run python -m examples.heatsink.monitor` (Textual).

## Tests

Every behavior change needs a test in `tests/`.

### Where a test goes

A test's place says which code it protects. Some places have rules of their own.

- Backend tests exercise real rendered widgets: `qtbot` for Qt, `App.run_test()` for
  Textual, and the Starlette test client for the web. It runs on `httpx2`, or on `httpx`
  before Python 3.11, as `httpx2` needs 3.11. A test that imports it writes
  `import httpx2 as httpx` under `if sys.version_info >= (3, 11):`, and `import httpx` under
  its `else:` (`tests/test_code_rules.py`).
- A backend's tests are in `tests/qtcore/`, `tests/textualcore/` or `tests/webcore/`, a
  module per family of `_renderers/` or per other module, such as `test_session.py`. A
  folder's `support.py` holds the helpers that several of its modules use, and its
  `conftest.py` the fixtures.
- A rule that every backend follows, such as "a field reports the user's text, not the text
  code sets", is tested once in `tests/contracts/`, a module per family. Its `driver`
  fixture runs each test on each backend, through a driver per backend that works the real
  widgets. A rule that one backend alone can break, such as an order of a toolkit's events,
  stays in that backend's folder.
- A new view gets an action in each driver's module of its family, such as `qtdriver/tables.py`,
  its key in the `VIEWS` of `driver/tables.py`, and a shared test
  (`tests/contracts/test_driver.py`).
- In `tests/contracts/`, test for every view the rule that a view's signals report the user's
  changes only, and what the user reads: a title, a name, a legend. What a drawing paints stays in
  each backend's folder.
- A test of an optional backend skips without its extra: `pytest.importorskip(...)` on a
  module that only the extra installs, or `collect_ignore_glob` in `tests/conftest.py` for a
  folder, as for `tests/qtcore/`. The `without-extras` CI job checks it.
- What only a browser shows, such as the page's scripts, htmx swaps, and the popup of
  the docs' images, goes in `tests/test_browser.py`, marked `browser`. These tests need
  the `browser` group and Chromium. Install Chromium once with
  `uv run --group browser playwright install chromium`, then run `make browser-test`.
- A new web route that acts, such as a post or a poll, gets a row in `_ACTING` of
  `tests/webcore/test_routes.py`: a fake browser follows its answer, as htmx does, and checks
  that the page shows what the app's code changed (a view, the page, the language). A route
  that only reads gets its reason in `_READING`. A test fails on a route in neither. A route
  that answers fragments renders them inside `_answering(request)` and sends them with `_answered`,
  which number the answer and send again what the page lost: the fake browser checks the number.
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
  To keep its windows off your screen on Linux, run it in Xvfb. `QT_QPA_PLATFORM=xcb`
  makes Qt use Xvfb. Without it, Qt opens them on a Wayland desktop, WSL's included:

  ```bash
  QT_QPA_PLATFORM=xcb xvfb-run -a make mesh-test
  ```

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
- A test that runs mypy inside the tests' process calls `run_mypy` (`tests/typechecking.py`), never
  `mypy.api` (`tests/test_code_rules.py`): mypy leaves Python's recursion limit at 16384 for the
  tests that run after it.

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
  `growth` makes the runs of both sizes about as long, and about 0.2 s or more, and gives the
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
the classes used in `webcore`, or a file of `css/`, run `make css`, and commit the built file.
`make css` downloads the Tailwind CLI and the daisyUI files once, into `css/vendor/`, which is not
committed. It needs no Node or npm. It checks the SHA-256 of each file against the one in the
`Makefile` and `make.ps1`, and fails when they differ. When you change `TAILWIND_VERSION` or
`DAISYUI_VERSION`, change the SHA-256 values in both files, and delete `css/vendor/`. A new
daisyUI version also needs `make web-deps`, which downloads its license.

Some style rules make Chromium compute the style of the whole page again each time the page adds or
removes an element. Such a rule has `:has()`, then a descendant without a class, an id, an attribute
or a tag, such as `.grid:not(:has(.wide)) > *`. A `div` or a `span` names too little: most of a page
is made of them. The same is true of a rule that has `:has()` and
`::placeholder`. Chromium keeps one list of what to restyle for all the `:has()` rules of a page:
one such rule adds everything to it. On a page of 1,900 elements, such rules slowed a filter that
updates four charts and a table: 280 ms in the browser instead of 90 ms.

Chromium also restyles each element of the page that has the name that follows a `:has()`. So name
an element that a page has few of, such as `.cui-editor-colors`, never one that each field has, such
as `input` or `.checkbox`. On a page of 990 fields, such names made each change restyle 2,165
elements instead of 16. To style a field according to what is around it, use one of
these forms:

- **An attribute of the field or of its group.** A field in error is found by its `aria-invalid`,
  which the page's script keeps in step with the message of its row. A rule such as
  `.input:has(+ [data-form-error])` can keep its `:has()`: it ends there, and styles the field that
  has it.
- **A variable that the group sets.** A grid of fields sets `--placed` after its `:has()`, and the
  rule of its cells reads the variable.

`css/daisyui.mjs` changes the rules of this kind that daisyUI has, as `make css` builds the file: a
rule written over them would leave them in the page. `tests/test_stylesheet.py` reads the built
file. It fails on a rule that names nothing, or only a common tag, after a `:has()`, also one that a
new version of daisyUI brings.

A rule for an element after another, such as `li + ::before` or `* + *`, has a similar cost. When
the element before has no class, id or attribute, and the one after has no name either, Chromium
restyles all that is in the parent of each element added or removed. Most views of a page have the
same parent. `div + div > .item` costs almost as much, as it names each `div`. Write
`li + li::before`, or `:not(:first-child)` for `* + *`. The same test fails on such a rule.

`test_an_action_restyles_what_it_changes_whatever_the_size_of_the_page`, in `tests/test_browser.py`,
counts the elements that Chromium restyles when the user checks a box, types, sorts a table or
filters a chart. The rows of its page hold fields. It fails when the count grows with the page for
the same action, also when a script of the page is the cause.

The page's scripts are committed in `webcore/static/`: htmx and its `hx-sse`
extension, uPlot, Cally, deck.gl, and three.js.
uPlot's stylesheet, `css/uPlot.min.css`, is committed too. The package then needs no download, and
the page works offline. `make web-deps` downloads these files from npm at the versions in the
`Makefile`, and checks their SHA-256. It adds Cally's license to `cally.js` as a comment. npm has
three.js as modules only: `make web-deps` makes one script of the parts that `js/three.js` names,
with esbuild, and checks the SHA-256 of the result too. esbuild is a binary without Node, downloaded
into `js/vendor/`, which is not committed. When `scenes.js` needs another name of three.js, add it
to `js/three.js`. `make web-deps` then fails and prints the new SHA-256: put it in
`THREE_BUNDLE_SHA256` and `$ThreeBundleSha256`, and run it again. It keeps the licenses of deck.gl,
three.js and uPlot beside their scripts, in `deckgl.LICENSE`, `three.LICENSE` and `uPlot.LICENSE`,
and daisyUI's beside `app.css`, in `daisyui.LICENSE`.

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

1. Change its version and its SHA-256 in the `Makefile` and in `make.ps1`. For three.js
   or esbuild, also change the SHA-256 of the script that esbuild makes (`THREE_BUNDLE_SHA256`,
   `$ThreeBundleSha256`).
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
- In `qtcore`, give a button, a check box, a menu, an action, a tab or a group box its text through
  `plain_title` (`qtcore/widgets/qplaintext.py`). Else Qt takes the `&` of "R&D" for the mark of a
  shortcut's letter, and shows "RD". A label (`plain_label`), a tooltip (`plain_tool_tip`) and an
  accessible name need no `plain_title`. A label of a pyqtgraph plot (a title, an axis' title or
  unit, a legend's name) takes its text through `plain_html`: it always reads HTML.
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
- In `qtcore`, give a widget built or moved after its window shows its place for Tab with
  `put_in_tab_order` (`qtcore/taborder.py`). Qt puts it after all the other fields of the window,
  whatever its place in the layout. Mark the end of a widget that holds others with `end_tab_order`
  once it is built. The `first` of `put_in_tab_order` is a button or a `tab_anchor`, never a scroll
  area. Never read the order with `nextInFocusChain`: with PySide, the app can crash.
- A view's signals report the user's changes only, so a renderer shows a value set by code without
  the widget reporting it. `refresh_attribute` blocks the signals of the widget on Qt, and the
  messages that its class and its bases define on Textual. What a child widget reports meanwhile,
  such as the line edit of a date field, doesn't reach the methods given to `_connect` on Qt: use
  `connect_slot` for a signal that the code's values change too, such as the matches of a search. On
  Textual, only a renderer outside ComposeUI blocks the messages of the widgets inside its own: a
  page of ComposeUI can hold a thousand, to walk at each change. In ComposeUI's renderers, block the
  child in the handler (its `prevent(...)`), or remember the text set, as `ComposeTextArea.set_text`
  does, so that the widget reports only another text. A composeui `Signal` is never blocked. Textual
  blocks nothing for `is_enabled` and `is_visible`, nor does Qt for the widget that the user is in:
  a field disabled as the user types reports the end of the edit.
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
- Read JSON that the app didn't write itself, such as a study file or a page's post, with
  `read_json` (`core/_json.py`), never `json.loads`: it refuses JSON nested too deep, which can
  stop the whole process. No code of `webcore` calls `json.loads` (`tests/test_code_rules.py`).
- The page's scripts in `webcore/static/` are classic scripts with JSDoc types, each one
  closure that shares only `window.ComposeUI`. Put a feature's
  code in the script of its domain (`page.js`, `tables.js`, `charts.js`, `maps.js`,
  `scenes.js`, `meshes.js`, `widgets.js`).
  `make js-check` must pass: type what you add, with a JSDoc cast rather than a runtime check
  that changes what the code does.
- Put imports that only typing needs under `if TYPE_CHECKING:`.
- Before you change code that holds state over time, write down its states and events, and what
  each event does in each state. The `state-machines` skill gives the method. It applies to jobs,
  threads and timers, `SqliteDatabase` locking, web sessions and post order, `page.js` loaders and
  swaps, reload, dialogs and screens, or a file being replaced.
- Before you change code whose cost grows with the data or the events, read the `performance`
  skill: work per row, point or session, per keystroke, mouse move or poll, a renderer's
  refresh, a query, an import at startup, or data kept in memory. Read it too before you change
  what a user's action on the web costs, even when that cost is fixed: a request, what the server
  sends, or what the page does without a request. It says where the cost comes from, how to
  measure a speed-up before you keep it, and how to test it.
- When you change code that a TLA+ spec of `specs/` models, change the spec in the same
  commit and run `make specs` (see [TLA+ specs](#tla-specs)). For a design that is not settled yet,
  you can write the spec before the code: the model checker finds a bad order of events sooner. A
  new spec adds the module it models to the file filter of the `specs` job in `ci.yml`.
- The `__all__` of each module of `composeui.core` except `backend` is its public API. The API
  reference shows only these names, and `tests/test_docs.py` checks that the docs and the examples
  import no other name. Add a name that apps use to `__all__`. The other names, also those that the
  backends import, can change in any release, except
  [those that the author of a widget uses](extending.md#the-names-that-you-can-use) and those of
  `composeui.testing`.
  `composeui/__init__.py` gives the names of the modules that apps use, for
  `import composeui as cui`: add a new such module there too (`tests/test_package.py`). The user
  guide, the widget pages and the pages of Deploying write `cui.<name>`.
- `core/backend.py` gathers the internal names that Qt, Textual and the web all use, such as
  `parse_decimal`: a change of one reaches the three. A backend imports them from there. The names
  that one or two backends use are in `INTERNAL_NAMES_LEFT` of `tests/test_code_rules.py`, which
  refuses a name that is not there. So a backend that needs another name of the core first looks
  for a public one. When every backend needs it, add it to `core/backend.py`. When two backends
  need the same rule, such as what a click on a table's row does, write it once in the core and add
  its name to the list. Else write it in the backend.
- The docs and new example apps declare a child view with `child(PipeForm)`, or
  `field(PipeForm, stretch=3)` to give it `fill`, `stretch` or `omit`, never with `Factory` or
  `factory=`, so that a reader learns one way. Keep `Factory` for a field that is not a view, such
  as a signal or a list. `tests/test_docs.py` checks the docs.
- Match the comment density of the code around: brief docstrings, and comments that explain
  why.

## More about development

These sections of the page have a page of their own:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Documentation site, CI, and releases](docs-site-ci-and-releases.md)
  - <a id="documentation-site" name="documentation-site"></a>
    [Documentation site](docs-site-ci-and-releases.md#documentation-site)
  - <a id="continuous-integration" name="continuous-integration"></a>
    [Continuous integration](docs-site-ci-and-releases.md#continuous-integration)
  - <a id="release" name="release"></a>
    [Release](docs-site-ci-and-releases.md#release)
