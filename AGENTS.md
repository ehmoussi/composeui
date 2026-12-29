# AGENTS.md

ComposeUI is a small, framework-agnostic MVVM layer for building UIs in Python. Views are typed
`attrs` classes; a `Renderer` binds each view to a toolkit widget; `Signal` objects carry events
between view, model and application code. See `README.md` for the overview and quickstart,
`docs/user-guide/` for each feature, `docs/widgets/` for each widget, `docs/examples-guide.md` for
the example apps, and `docs/technical-guide.md` for the architecture and development.

## Setup

- Package manager: [uv](https://docs.astral.sh/uv/). Python `>=3.9` (`.python-version` pins 3.9).
- Install everything needed for development:

  ```bash
  uv sync --group dev --all-extras   # extras: pyside6, tui (Textual), web (Starlette), report, mesh, vtk, terminal-images, reload
  ```

  Add `--group textual-dev` for Textual's console (`textual console`). It is not in `dev`:
  it installs Textual, which the tests without extras must not find.

- Always run tools through `uv run` (or the `make` targets below), never a global Python.
- Run `make hooks` once in a clone: the hooks of `.githooks/` refuse a commit on `main`, a
  branch with a slash, and a message that breaks the rules of "Commits".

## Commands

```bash
make lint    # ruff format + ruff check --fix
make mypy    # mypy on composeui, examples and tests, Qt binding resolved to PySide6
make typecheck  # mypy on source + tests; Pyright, Pyrefly and ty on tests
make pyright pyrefly ty  # individual test checkers
make type-coverage  # each `Any` and ignore that Pyrefly finds in src/, before a release
make test    # pytest tests in parallel, Qt offscreen, with coverage (browser tests excluded)
make slow-test  # the tests three times, one side of their races late each time (SLOW_TESTS)
make mesh-test  # the mesh view's tests with VTK, on a display (not offscreen)
make hooks   # git's hooks of .githooks/ in this clone (core.hooksPath)
make browser-test  # the web backend in headless Chromium (tests/test_browser.py, Playwright)
make translations  # each app's catalogs against the text it translates (TRANSLATED_MAIN_VIEWS)
make js-check  # the page's scripts against their JSDoc types (TypeScript's compiler, no Node)
make specs  # the TLA+ specs of specs/, and the code's runs against them, in everystate (no Java)
make check   # lint + mypy + translations + js-check
make all     # clean + check + test
make css     # rebuild webcore/static/app.css after changing css/ or classes in webcore (commit it)
make web-deps  # htmx, uPlot, Cally, deck.gl and vtk.js from npm at pinned versions and SHA-256 (commit them)
make docs    # Sphinx + MyST site in docs/_build/html, warnings as errors (needs `--group docs`)
make screenshots   # docs/images/<example>-<backend>.png for the docs and README (Chromium)
make widget-screenshots  # docs/images/widgets/<class>-<backend>.png for the widget catalog
```

On Windows without `make`, the matching targets are in `make.ps1`. Run
`.\make.ps1 translations test` to match the Windows CI job. The Linux `check` job runs
`make mypy`. The `browser` job runs `make js-check`. Locally, `make check` includes both.
In PowerShell, use `-Examples gallery, velib` for `EXAMPLES`, `-TailwindPlatform` for
`TAILWIND_PLATFORM`, `-TscPlatform` for `TSC_PLATFORM`, `-EverystatePlatform` for
`EVERYSTATE_PLATFORM`, `-Workers` for `PYTEST_WORKERS`, and `-SlowTests` for `SLOW_TESTS`.
Keep `make.ps1` in step with the `Makefile`, including its `$TranslatedMainViews` list
(`TRANSLATED_MAIN_VIEWS`): `tests/test_code_rules.py` checks both.

`make mypy` checks source, examples and tests together. It installs the `browser` group and
all extras so every test import resolves; Chromium is not needed. The other checker targets
also install the `typecheck` group. The locked version of Playwright's `greenlet` dependency has
no prebuilt wheel for Python 3.9 on Windows x64. Use Python 3.13 to install the `browser` group
on this platform, or use a C++20 compiler to build `greenlet`.

Run a single test file or test:

```bash
QT_QPA_PLATFORM=offscreen uv run pytest tests/qtcore/test_choices.py -k combobox
```

`QT_QPA_PLATFORM=offscreen` is required for Qt tests in a headless environment (CI, WSL,
agents). Run the examples with `uv run python -m examples.gallery --backend qt` (or
`textual`, or `web`) or `uv run python -m examples.heatsink.monitor` (Textual).

## Project layout

```
src/composeui/
  cli.py         # the `composeui` command (`composeui run app.py`, `composeui translations`)
  core/          # toolkit-agnostic: views, signals, renderer base, application, registry
    _views/      # the views, a module per family (view.py exports them)
  qtcore/        # Qt backend via qtpy (QtApplication, qtrenderer.py, custom widgets/)
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
  textualcore/   # Textual (TUI) backend
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
  webcore/       # Web backend (Starlette + htmx + daisyUI); static/app.css is built
    _renderers/  # its renderers, a module per family (renderers.py maps their keys)
css/             # source of webcore/static/app.css (`make css`; tools land in css/vendor/)
js/              # the scripts' type check (`make js-check`; TypeScript lands in js/vendor/)
specs/           # TLA+ specs, checked by everystate (`make specs`; it lands in specs/vendor/)
scripts/         # the typing scan of src/ (`make type-coverage`), the scripts that write the examples' data
src/examples/    # example apps (gallery.py, earthquakes/dashboard.py, ...), also used by tests; not in the wheel
tests/           # pytest suite (pytest-qt, pytest-asyncio, Textual run_test pilot)
  qtcore/        # the Qt backend's tests, a module per family, as in _renderers/
  textualcore/   # the Textual backend's tests, a module per family, as in _renderers/
  webcore/       # the web backend's tests, a module per family or per other webcore module
  contracts/     # the rules every backend follows, each test run on each backend
docs/            # user guide, widget pages, deploying, examples guide, technical guide; Sphinx site (conf.py, api/, _ext/)
```

## Architecture rules

- **`composeui.core` must never import a backend** (Qt, Textual, Starlette) at import time.
  Backends are resolved lazily through `composeui.core.registry`.
- **Backend registration:** each `RendererType` member's value is a `Backend`: the dotted
  paths of the backend's renderers module, exposing a
  `RENDERERS: dict[str, Callable[[Any], Renderer]]` mapping, and of its application module,
  exposing `APPLICATION` and `MODEL_APPLICATION` (what `core.application.run` starts),
  plus the extra that installs its dependencies and their top-level modules (`run` names
  the extra when one is missing). A view picks its renderer by its `_renderer_key` class variable. A
  backend that doesn't register a key simply doesn't render that view (returns `None`), so partial
  backends are fine. A package outside ComposeUI adds renderers with an entry point of the
  `composeui.renderers` group per backend (`core/registry.py`); a backend loads a package's
  renderers only for a key it lacks whose first part names that package. On the
  web, a view defined with `define_view(web=WebWidget(...))` gets the `"web_widget"` renderer
  before its package's renderers are searched, and one that names its own renderer class, such as
  `define_view(qt="my_app.qt_widgets:QtAngle")`, gets that class. On a backend without a renderer
  for its key, such a view, as a form row, gets the renderer of the view that it subclasses, such
  as `SliderView`.
- **Adding a widget:** define the view in the `core/_views/` module of its family (set
  `_renderer_key`) and export it in the `__all__` of `core/view.py`, then add a
  renderer + `RENDERERS` entry in each backend that should support it, plus tests per backend.
  The tests go in the backend's test module of the family, such as `tests/qtcore/test_tables.py`.
  In each backend, the renderer goes in the backend's `_renderers/` module of its
  family (a new module for a new family), and its entry in the backend's `renderers.py`.
- **Qt renderer modules:** `qtrenderer.py` holds only `QtWidgetRenderer`, the shared
  main-thread invoker, type variables and the widget-size constant. Each module of
  `qtcore/_renderers/` holds one family, as on the web. `forms.py` owns `_widget_of` and the
  form-row widget cache; `containers.py` owns shared layout and dialog-parent helpers.
  `navigation.py` holds the main renderer, window, router and sidebar. `maprenderer.py`
  stays lazy: `graphics.py` loads it only when a map is rendered, not with the backend.
- **Textual renderer modules:** `textualrenderer.py` holds only `TextualWidgetRenderer` and
  shared thread and mount helpers. Each module of `textualcore/_renderers/` holds one family,
  as on the web. `forms.py` owns `_widget_of` and the form-row widget cache; `actions.py`
  owns `_ComposeUIApp` with its action dispatch and key bindings. `navigation.py` holds the
  main renderer, router and sidebar.
- **Web renderer modules:** `webrenderer.py` holds only the base `WebRenderer` and the helpers
  that several families share. A module of `_renderers/` holds one family: split one that
  starts to mix two, whatever its length. The base names no concrete renderer: to treat one
  apart, add a hook with a default, as `is_drawn_apart` and `shows` do.
- **Imports between modules:** a family module imports another family's module directly, never
  `renderers.py`, which only maps keys; a module of `_views/` never imports `core/view.py`,
  which only exports. Both would make import cycles (`tests/test_code_rules.py`).
- **View modules:** `core/_views/base.py` holds `View`, `define_view`, the converter and the helpers
  that several families share; `_views/main.py` holds `MainView` and the state code, which may
  name any view. A module of `_views/` holds one family, as on the web. The base names no
  concrete view: add a method with a default to `View`, as `_check_again` and `_keep_model` do.
- **Adding a backend:** add one `RendererType` member in `core/registry.py` (with its extra
  in `pyproject.toml`), one
  `RENDERERS` mapping in the new backend's renderers module, and its application classes
  (built from `build_main_view=`, plus `build_model=`/`setup_model=` for the model one) as
  `APPLICATION`/`MODEL_APPLICATION`. The views (`core/view.py`, `core/_views/`) should not
  need changes.
- **Renderer contract:** implement `render`, `refresh_attribute` and the
  `_refresh_dispatcher` (one handler per view attribute the renderer cares about; a missing
  handler raises `MissingRefreshAttributeFunctionError`, except for a field that a subclass
  adds without a `_renderer_key` of its own, which holds data: `_added_fields` in
  `core/_views/base.py`). So a view of ComposeUI that adds fields to another sets
  `_renderer_key` again (`tests/test_renderer_registry.py`). The user's changes reach the view
  from the widget's signals, set inside `stop_refresh()`.
- Views are reactive: setting a view attribute pushes the change to its renderer. Don't add
  manual `update()`/`refresh()` calls.
- `Signal.connect` injects its owning `view` and the app's `main_view` and `model` as keyword
  arguments based on the callback's parameter names; keep those names exact.
  `Application.connect` supplies its explicit `view` instead, which need not own the signal.
- View state is (de)serialized with `cattrs` (`MainView.save_state` / `load_state`); new view
  fields must remain serializable, or be excluded like `Signal`/`Renderer`/`Validator` fields.
- A view makes each signal on the first read of its field. Code that walks a view's fields uses
  `view_fields`, which leaves the signals out: a `getattr` on every field makes them all. Emit a
  signal that often has no callback, such as `checked`, with `emit_if_made`.

## Code style

- `ruff` with `select = ["ALL"]` and line length 100; see `pyproject.toml` for the ignore list.
  Fix lint properly rather than adding `noqa`. A justified one says why, e.g.
  `# noqa: SLF001 (shared task lifecycle)`, or in a comment above it.
- `tests/test_code_rules.py` and `tests/test_docs.py` check the rules of this file that a
  script can. Make a new such rule a test, and keep its sentence here for its intent.
- `mypy` must pass in strict mode, with the extra checks in `pyproject.toml`. Fully
  type-annotate new code; the package ships `py.typed`. Mark each method that
  overrides a base class's method with `@override` from `typing_extensions`, below
  `@property` when the method has one.
- Every Python module starts with `from __future__ import annotations` (after its docstring).
  Ruff enforces it (`required-imports`, rule I002) and `make lint` adds it to a new file.
  Annotations are then strings, so: don't quote them; define views at module level, where
  `attrs` resolves their field types (a test may define one in its function to use its
  `tmp_path`, typing fields with the module's names only). Give `cattrs` hooks
  their type explicitly (`CONVERTER.register_structure_hook(cls, func)`) rather than as a
  bare decorator, which reads the annotation.
- Import a view field's type at run time in the module that defines the view, not under
  `TYPE_CHECKING`: `attrs` resolves it there. Ruff knows (`runtime-evaluated-decorators` lists
  `define_view` and `attrs.frozen`). A module of `core/_views/` that `main.py` imports can't
  name `MainView` in a field: only `base.py` gets it, from `main.py`.
- Stay compatible with Python 3.9: use `Optional[...]`/`Union[...]`, not `X | Y`, in
  annotations that `attrs`/`cattrs` evaluate at runtime (view fields), since `X | Y` fails
  there on 3.9 (ruff's `keep-runtime-typing` stops pyupgrade from rewriting them).
- **Make an invalid state impossible to write; test only what a type can't see.** A test checks
  the cases it builds; mypy refuses the bad value everywhere. Three forms:
  - **A decision on an enum of `composeui.core` names each value, then calls `assert_never`**
    (`typing_extensions`), not a `dict` of its values, such as a renderer's table of each
    `ButtonVariant` or `Align`, nor a module's group of some values, such as `_DRAWN_KINDS`.
    mypy doesn't check that a `dict` has every key: a value added to the view raises `KeyError`
    in the backend that no one updated, at run time, and a group leaves it out without a word.
    Python 3.9 has no `match`: write one `if value is X:` per value. Coverage skips the
    `assert_never` line. A sequence whose order is what it says, such as the order to parse in,
    is not a group: the test lists it apart. `tests/test_code_rules.py` refuses a new table or
    group, and lists those of today. When you change a module that has one, propose to convert
    it; don't convert it unasked.
  - **Prefer one field for fields that are set together:** one `Optional` class whose fields are
    required, not two `Optional` fields that must agree.
  - **Prefer other classes for kinds with other fields,** not one class with `Optional` fields.
    When the caller handles each kind apart, return them apart, so that it needs no
    `isinstance`.

  When code that you change breaks the second or third form, say so and propose the change.
  A type change to a public class changes the API: weigh it, let the user decide, say so in its
  commit, and mark its changelog line `**Breaking:**`. A type sees one process and one
  language. The browser's JavaScript, the order of events between the main thread and a job,
  and a widget's life still need the `state-machines` table and their tests.
- Use `qtpy` imports, never `PySide6`/`PyQt*` directly, in `qtcore`.
- A Qt renderer connects a widget's signal to its own methods with `_connect`, e.g.
  `self._connect(widget.toggled, self._update_checked)`, and to a view's signal with
  `_relay`, e.g. `self._relay(self._view.toggled, widget.toggled)`. Both build a `QtSlot`
  (`qtcore/qtslot.py`), a `QObject` child of the widget, that PySide connects as a Qt slot.
  PySide searches its whole table of other connections, such as to a lambda, each time a
  sender is deleted: keep those for a widget that a page has few of, such as a table.
  Each `QtSlot` takes time to make: pass all the methods of one signal to one `_connect`, in
  order, e.g.
  `self._connect(widget.toggled, self._update_checked, self._view.toggled.call_callbacks)`.
  A widget's own slots, methods of a `QObject`, need no `QtSlot`.
- A view's signals report the user's changes only: a renderer shows a value set by code
  without the widget reporting it. Qt blocks the widget's signals in `refresh_attribute`, but
  not a child widget's, such as a date field's line edit. Textual sets the value
  through a widget method: under `prevent(...)`, as `ComposeInput.set_value` does, or by
  remembering the text set, as `ComposeTextArea.set_text` does, so that the widget reports only
  another text.
- Set a view's field without its hooks with `set_value` (`core/reactivity.py`) only, never with
  `object.__setattr__` or the view's `__dict__`: a write that `watch_writes` doesn't hear leaves
  a saved study with unsaved changes after a callback that isn't the user's.
- In `webcore`, build HTML with `Html(template).format(...)` (`webcore/markup.py`), which
  escapes every value, never an f-string (see the `web-security` skill). `Html` is a `Markup`
  that reads each template once: `Markup(template).format` reads it again at each call.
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
  `meshes.js`, `widgets.js`).
  `make js-check` must pass: type what you add, with a JSDoc cast rather than a runtime check
  that changes what the code does.
- Put imports only needed for typing under `if TYPE_CHECKING:`.
- Load the `state-machines` skill before you change code that holds state over time: jobs,
  threads and timers, `SqliteDatabase` locking, web sessions and post order, `page.js` loaders and
  swaps, reload, dialogs and screens, or a file being replaced.
- Load the `performance` skill before you change code whose cost grows with the data or the
  events: work per row, point or session, per keystroke, mouse move or poll, a renderer's
  refresh, a query, an import at startup, data kept in memory. Load it before a speed-up too, and
  before you change what a user's action on the web costs, even when that cost is fixed: a request,
  what the server sends, or what the page does without a request.
- When you change code that a TLA+ spec of `specs/` models, change the spec in the same
  commit and run `make specs`. `RepeatingTasks.tla` models `Task`'s repeats in `core/jobs.py`,
  and `LogOut.tla` the web's Log out in `webcore/routes.py` and `webcore/session.py`.
  The spec can come before the code, for a design that is not settled yet. A new spec adds the
  module it models to the file filter of the `specs` job in `ci.yml`.
- A spec's `.cfg` records what checking it finds (`\* checked: N distinct states, depth D`):
  change the line with the spec. A checker that misses states finds fewer and passes a broken
  spec. CI checks the same numbers with TLC when `EVERYSTATE_VERSION` changes.
- `make specs` also records runs of the real code and checks that the spec allows each
  (`everystate conform`): `specs/log_out_traces.py` for `LogOut.tla`. When the spec's variables
  or the code they read change, change the recorder too. A run that the spec doesn't allow means
  that the spec no longer describes the code: fix the spec or the code, not the run.
- The public API is the `__all__` of each `composeui.core` module: the API reference shows
  only it, and `tests/test_docs.py` checks that the docs and examples import nothing else.
  Add a name that apps use to it. The other names, also those the backends import, can
  change in any release. `composeui/__init__.py` gives the names of the modules that apps
  use, for `import composeui as cui`: a new such module goes there too
  (`tests/test_package.py`). The user guide, the widget pages and the pages
  of Deploying write `cui.<name>`.
- The docs and new example apps declare a child view with `child(PipeForm)`, or
  `attrs.field(default=child(PipeForm), metadata=...)`, never with `Factory` or `factory=`, so
  that a reader learns one way. Keep `Factory` for a field that is not a view, such as a signal or
  a list. `tests/test_docs.py` checks the docs.
- Match the existing comment density: brief docstrings, comments explain *why*.

## Plan before you change the code

- Before you change code, tests or documentation, give the user a plan, discuss it, and wait
  for their approval. Keep it short, in this order:
  1. The problem, on a small example: what a user of the app does, expects and gets.
  2. The change, on the real code: what happens today, step by step, with the cause for a bug,
     and what you change there. Say why a simpler option, such as no change, is not enough.
  3. The rest, in a line each: the API, the backends, the risks, what can't be checked before the
     merge, the tests and the behavior each one protects, the documentation and the changelog.
  4. One question, on the main change, with what each answer gives and costs. Settle the details
     yourself, and say what you chose.
- The user does not have this code in mind. Be concrete: say what a name does in this change, not
  what it means in general.
- Keep the same example and the same words from one message to the next. When you leave out
  something that you said before, say so.
- When the user did not understand, do not repeat the plan or make it vaguer. Explain only the
  part that they did not understand, with a more concrete example.
- Once the user approves the plan, do all of it, tests and documentation included, without
  asking again. Ask again only when the work must leave the plan: another design, a test or a page
  to delete, or a finding that "Handle a finding" says to ask about.
- Handle each finding in what the change touches as "Handle a finding" says. When another rule or a
  skill says to propose a fix first, propose it.
- Before you report the work done, start subagents to review the branch's whole diff
  (`git diff origin/main...`), not only the last step. Give each subagent the diff and its
  task, not your conclusions, so that it does not only confirm them:
  - **One subagent per skill that applies, except `documentation-style`.** A skill applies
    when the diff changes what its description names, such as `state-machines` for a job or a
    timer, or `web-security` for a route. Skip the others, even on a large diff.
  - **One subagent for the documentation, also when the diff changes no documentation.** It
    searches `README.md`, `docs/`, the docstrings, `docs/_site/llms.txt`,
    `docs/_site/skills/composeui/SKILL.md`, `CHANGELOG.md`, `ROADMAP.md`, this file and
    `.agents/skills/` for each name and behavior that the diff changes. It reports the text
    that no longer matches the code. It applies the `documentation-style` skill to the text
    that it reads.
- Ask each subagent to rate its findings, as "Handle a finding" says. Then judge each finding
  yourself, in the code: a subagent can be wrong.
  - Check that the problem is real. Reject a finding only when it is false.
  - Rate it yourself, with your own scenario, likelihood and severity. Do not take the subagent's
    rating as it is: you know the change and what the user asked for, and it does not.
  - When the two ratings differ, look for the fact that explains it, such as a caller that the
    subagent did not read. Without one, keep the higher rating.
- Review at most twice. The first review reads the whole diff. Start the second one only when a fix
  changes behavior or adds code. It reads those fixes only, with the subagents whose skill they
  concern. After it, check your fixes yourself. Start a subagent again only for the fix of a finding
  that is common or severe.
- Report which subagents ran, what you fixed, which findings you rejected as false, with the reason,
  which ones became an issue, and which ones you left, with a line for each. Give both ratings when
  they differ.

### Handle a finding

A finding is a limitation or a defect that you or a subagent found. Two kinds need no rating:

- **A broken rule in what the change adds or changes**, such as a rule of this file or of a skill,
  or a text that no longer matches the code: fix it.
- **A limitation that the approved plan states:** the user decided it. Give it a line in the final
  report.

Rate each other finding, so that the work goes to what people meet:

1. **The scenario.** Say what a user of an app, or a developer who uses ComposeUI, does to meet the
   problem, in a plausible app. If you find no such scenario, say so.
2. **The likelihood** that real use meets it:
   - **Common:** normal use meets it, such as a wrong bar once the user filters a chart.
   - **Occasional:** it needs a particular but credible situation, such as a network that fails.
   - **Rare:** it needs several coincidences, such as two clicks 5 ms apart while the network fails,
     or you found no real use that meets it.
3. **The severity** if it happens. Lost data, a security hole, a wrong result that nothing signals,
   and an app that stops or stays blocked are severe. An inconvenience is not.

Rate from the code and the scenario, not from how hard the fix is. When you hesitate between two
likelihoods, give the higher one. A test that fails by chance is common: CI runs it each time.

Then act on the rating, and on where the problem comes from:

| | The change made it, or made it worse | It was there before |
| --- | --- | --- |
| Common or occasional | Fix it | Fix it if the fix is small, else an issue |
| Rare and severe | Fix it if the fix is small, else ask the user | Fix it if the fix is small, else an issue |
| Rare and not severe | A line in the final report | A line in the final report |

- A fix is small when it changes a few lines, in a file that the change already touches, without a
  change of the API. The fix of a finding that was there before gets a commit of its own.
- When the table says to fix a finding and you can't, say what prevents it, and ask the user.
- Ask at once when the answer can change the design. Keep the other questions, and the issues to
  open, for one list. Give it after the last review and before the full test run, because a fix
  after the run needs a new run. Give each one its scenario, its rating and your advice. Open the
  issues once the user agrees.
- Never open an issue for a security hole: issues are public. Tell the user only.

### Label an issue

An issue for a finding holds its scenario, its rating, its cause in the code and what a fix needs.
Search the open issues and "Known problems" in `ROADMAP.md` first. When the problem is already
there, propose what to add, and open nothing. Give an issue these labels:

- **Its kind:** `bug`, `enhancement`, `performance`, `documentation` or `tests`.
- **Its part:** one or more of `core`, `qt`, `textual` and `web`.
- **Its likelihood:** `common`, `occasional` or `rare`.
- **Its severity:** `severe`, or no label.
- **Its origin:** `found in review`, for one that an agent found and no user reported.

## Testing

- Every behavior change needs a test in `tests/`. Backend tests should exercise real rendered
  widgets (`qtbot` for Qt, `App.run_test()` for Textual, the Starlette test client for web).
  The test client runs on `httpx2`, or on `httpx` before Python 3.11, as `httpx2` needs 3.11.
  A test that imports it writes `import httpx2 as httpx` under
  `if sys.version_info >= (3, 11):`, and `import httpx` under its `else:`
  (`tests/test_code_rules.py`).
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
  module only the extra installs, or `collect_ignore_glob` in `tests/conftest.py` for a
  folder. CI's `without-extras` job checks it.
- `make test` runs the tests in parallel, a worker per CPU (pytest-xdist): a test must not
  depend on another's state or order. Without `-n`, `pytest` runs them one after another.
  Set fewer workers on a machine short of memory: `make test PYTEST_WORKERS=8`.
- `tests/conftest.py` turns off automatic garbage collection, and collects on the main thread
  after each test: PySide can crash when a job's thread collects a main view that a test dropped.
- A test that runs mypy inside the tests' process calls `run_mypy` (`tests/typechecking.py`), never
  `mypy.api` (`tests/test_code_rules.py`): mypy leaves Python's recursion limit at 16384 for the
  tests that run after it.
- A test that runs 5 minutes has hung: pytest prints the stack of each of its threads
  (`faulthandler_timeout` in `pyproject.toml`), which names the test and the wait that holds it.
  CI stops the Windows and macOS jobs after 30 minutes: their log shows the stack.
- A test that reads what a worker thread or a job does waits for that work, not for a fixed
  number of pauses: `await app.workers.wait_for_complete()` after a Textual file action,
  `main_view.jobs.wait()` for a job, `qtbot.waitUntil(...)` on Qt. On the web, a test reads
  the views only after a request that follows the job's result (`GET /_composeui/jobs`): the
  job's thread sets a flag such as `has_result` before its reactive methods fill the views. A
  slow CI runner (Windows, Python 3.9) fails a fixed wait. See the `test-audit` skill ("Waiting for
  work on another thread").
- Concurrency coverage must not depend on scheduling. Explicitly arrange and verify the
  waiting, cancellation, or cleanup state that a test protects. Do not rely on incidental
  execution, elapsed time, or a fixed number of event-loop turns. Required coverage must
  remain exercised on platforms where other tests are skipped.
- Fix a flaky test from a failure that you cause. Stretch the timer or delay the work that the
  test races, show that the test then fails each time, and show that the fix passes in the
  same condition. A fix of a guessed cause lets the failure come back. Toolkits have timers
  too: a Textual `Button` ignores a click for 0.2 s after a press.
- `make slow-test` runs the tests as a slow runner does, three times: with the test's own
  steps late, with every thread late, and with every Textual timer late (`--slow-runner`,
  `tests/slow_runner.py`). A test that waits by chance fails there each time, on any machine.
  Run it on a test that you add or change: `make slow-test SLOW_TESTS=tests/<module>.py`.
  It doesn't slow Qt's own timers.
- `make test` runs Qt offscreen, which has no OpenGL widget for VTK: it leaves out the mesh
  view's VTK renderer, `qtcore/meshrenderer.py` and `qtcore/widgets/qmesh.py`. `make mesh-test`
  runs its tests in a window and measures them, on a display: on Linux, X or Wayland, or Xvfb,
  with Mesa's software OpenGL. CI's `mesh` job runs it on Linux, Windows and macOS, for a
  change of the mesh view, its tests or its dependencies, and for each push to `main`.
- Don't wait for a value that later work replaces, such as a repeating task's result or a
  progress report: hold that work with an event until the test has read the value. On
  Textual, wait for what a timer or a thread makes with `_wait_until`, and click a button
  that may not take a click yet with `_click_laid_out` (`tests/textualcore/support.py`).
- What only a browser shows (the page's scripts, htmx swaps) goes in `tests/test_browser.py`,
  marked `browser`. It needs the `browser` group and a Chromium:
  `uv run --group browser playwright install chromium` once, then `make browser-test`.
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
- A change that makes work grow more slowly with its size gets a test of `growth`
  (`tests/growth.py`) when the old cost is a clear part of what the user waits for, at the
  sizes that apps reach: the ratio of the work's times at a size and at 4 times the size
  (16 times for work that must not grow), which doesn't depend on the machine. A smaller gain
  gets its measurement in the pull request, not a test. Never compare a time with a fixed
  limit. See the `performance` skill ("Test").
- Use a Hypothesis property test when two implementations must agree (`SqliteSource` or
  `DataFrameSource` and `ListSource`) or for a rule of a pure function; not for rendered
  widgets or the browser, too slow for many inputs. Draw from small pools of values, so that
  cells are often equal (wide random values rarely fail); pin each input that found a bug
  with `@example(...)`; `reject()` only for the reason the test expects; and break the code
  to show the property fails. On CI (`CI` set), `tests/conftest.py` loads Hypothesis's `ci`
  profile: the same inputs each run. Locally, new ones each run, without a time limit. See
  the `test-audit` skill ("Property-based tests (Hypothesis)").
- `make test` fails below 100% coverage of lines and branches (`fail_under` in
  `pyproject.toml`, child processes included). A new line comes with its test, or with a
  `# pragma: no cover` that says why no test reaches it. A line only POSIX runs gets a
  `# posix only` comment, which coverage leaves out on Windows (`make.ps1`). A line only
  Windows runs gets a `# windows only` comment, which coverage leaves out elsewhere
  (`Makefile`).
- `make check test` must be clean before committing; CI (`.github/workflows/ci.yml`) runs the same
  checks on Python 3.9 to 3.14 for every pull request and push to `main`, and the tests on Windows
  (`.\make.ps1 translations test`) on Python 3.9 and 3.14. On macOS (`make translations test`), a
  pull request runs them on Python 3.14 only, and not at all for a change that can't act otherwise
  on macOS (the `changes` job of `ci.yml` lists its files). A push to `main` runs them on 3.9 too.
  To check a pushed branch before its pull request, run `gh workflow run ci.yml --ref <branch>`: it
  runs the checks of a pull request but `repeat` and `slow`, on Python 3.9 and 3.14 on Linux and on
  3.9 on Windows and macOS, and doesn't count for the merge. A change of only the documentation
  (`docs/`, Markdown files) and benchmark results (`benchmarks/results/`) runs only the docs job:
  the site build, docs lint, and documentation tests. The existing mypy matrix also checks tests.
  Separate CI jobs run Pyright, Pyrefly and ty on tests on Python 3.9. The `repeat` job runs each
  test module that a pull request adds or changes 20 times on Windows with Python 3.9, fewer when
  many modules change: a test that passes by chance fails there before it reaches `main`. The `slow`
  job runs the same modules with `make slow-test`.
- CI chooses the `macos`, `mesh` and `specs` jobs from the files that the branch changes. When it
  leaves one out and your change can still break it, run it with
  `gh workflow run ci.yml --ref <branch> -f only=macos` (or `mesh`, or `specs`). Examples for macOS
  are how the app stops, a process, a file's path, or a keyboard shortcut. On macOS, this run tests
  Python 3.9 only. GitHub doesn't wait for it: tell the user to wait for it before the merge.

## Documentation

Load the `documentation-style` skill before you write or review documentation: `README.md`,
`docs/`, docstrings, `ROADMAP.md`, this file, or a skill. It holds the writing rules, which
document owns what, and the checks.

- **Change the docs in the commit that changes the behavior.** A change that users see gets a line
  under "Unreleased" in `CHANGELOG.md`, written as the `documentation-style` skill says ("Write a
  changelog line"). A new view gets a section in its page of `docs/widgets/`, or of
  `docs/user-guide/` when a page there owns its topic (the form and its basic fields, a layout, a
  part of the main view, the language or theme menu), and a class docstring, which the widget
  catalog shows. Add its section to `docs/_ext/widgetguide.py`, which the catalog links to, and its
  card to the widget gallery (`src/examples/gallery.py`), from which `make widget-screenshots` takes
  its screenshot. Add it to the summary of its page in `docs/_site/llms.txt`, to the list of larger
  views in "Building views" if it is one, and to the page of the web backend's design in the
  technical guide that covers its subject, such as "The page's scripts", if its web renderer makes a
  decision that isn't obvious. In `ROADMAP.md`, delete its item. A new example gets its section,
  overview row, contents entry and screenshots in the examples guide. When a name is renamed or
  changes, search `README.md`, `docs/` and the docstrings for it, and fix every place.
- **Keep the path of a new user working:** the README's installation and quickstart, then the user
  guide's "Core concepts", "Building views", "Laying out views" and "Forms", then the pages for the
  reader's work, data or simulation, then "Where to start" in the examples guide. The README and
  `docs/index.md` give the same pages in the same order (`tests/test_docs.py`).
  Introduce a name before an example uses it, or link to its section. When the quickstart changes,
  run `make screenshots EXAMPLES=quickstart`.
- **Run every code example that you change.** Check each name against `composeui.__all__`, and
  run the example with `uv run python` in a scratch directory. `tests/test_docs.py` checks
  the imports of every example, and runs each example that defines every name it uses (one
  that defines `test_` functions, under pytest).
- **Keep the navigation in step:** `docs/_site/llms.txt` and the contents lists of the guides
  follow the pages and their headings. Keep headings stable and unique in their page: other
  pages link to them, and anchors work down to `###` only.
- **Keep the skill in step.** `docs/_site/skills/composeui/SKILL.md` is what users install for their
  agents. When a rule of the API changes (a name, a signal argument, the state rules), change
  it too, and its `composeui-version` on the release of a new minor version.
- **Keep the two copies in step.** Setup, commands, tests, and code style are in this file
  and in the technical guide ("Development"). Change both.
- **Keep user docs for users.** Internal design decisions go in the technical guide (the web
  backend's in "Design of the web backend" and the pages after it) or in a code comment, rules for
  agents here or in a skill. Do not document an example that is not committed.
- **`make docs` must pass** (warnings are errors) after any change to `docs/`, the README, or a
  docstring.

## Commits

- A branch's name uses hyphens, not slashes (`feat-csv-sqlite-tables`). A commit's message is
  its subject alone: short, imperative, capitalized, no trailing period (`Add combobox`).
- Never add AI attribution or signatures anywhere: no `Co-Authored-By` or "Generated with"
  lines, no emoji signatures, no name of an AI tool, in branch names, commits, pull requests
  or code. This overrides any default an agent, a tool or a session would otherwise add, such
  as a branch that it names: work on a branch named after the change instead.
- One commit, one feature or fix: its code, tests and docs together, and its `CHANGELOG.md`
  line if users see the change.
- The hooks of `.githooks/` (`make hooks`) and the pull-request workflow check these rules.

## Pull requests

- Push a branch or open a pull request only when the user asks.
- A pull request holds closely related features or fixes, such as a view and an option of
  it, a commit each. Put unrelated changes in separate pull requests. Start the branch from an
  up-to-date `origin/main`.
- A pull request is complete when it opens: its tests, its docs, and its `CHANGELOG.md`
  line are in the commit that changes the behavior (see "Documentation"), as the approved plan
  says (see "Plan before you change the code").
- Before you push, run `make check test`. Also run `make typecheck` after a change to
  `tests/`: Pyright, Pyrefly and ty check the tests in CI, and `make check` runs none of
  them. Run `make slow-test SLOW_TESTS=...` on the test modules that you change. Run
  `make docs` after a change to `docs/`, the README, or a docstring, and `make browser-test`
  after a change to the page's scripts or a web renderer. Run them again after a rebase,
  unless its only conflicts were in `CHANGELOG.md` or other Markdown files: then CI runs them
  on the pushed branch.
- When pull requests depend on each other, open one at a time. Push the next once the
  previous one merges, rebased on `origin/main` and checked again.
- Of two pull requests that conflict, the one with the lower number goes first. Rebase yours on
  the other's branch at once, and open it as a draft on `main`. Rebase it again when that branch
  changes. Once the other merges, rebase only your commits on `origin/main`, push, and take yours
  out of draft.
- When the wait gets too long, ask the user what to do.
- The title is the commit's subject, or for several commits, one subject that covers them.
  The body says what was wrong or missing, what changes, and which tests cover it, commit by
  commit, without AI attribution (see "Commits").
- Write the body for a reviewer who did not see the conversation, not as a reply to the
  user: no "I", "you", "as asked" or "as discussed", no thanks or apologies. Describe the
  code and its behavior, in the style of the documentation (see the `documentation-style`
  skill).
- Stage the files of the change by name: never `git add -A`, which takes unrelated files,
  such as screenshots left in the repository's root.
- When a check fails for an unrelated reason, such as a flaky browser test, show that
  `main` fails the same way before you say so.
- After you push, follow the pull request's CI until it passes, or until each failure left is
  one that the branch does not cause. Fold each fix into the commit that it belongs to, run the
  checks of "Before you push" again, push with `git push --force-with-lease`, and follow the CI
  again. Never merge a pull request: the user merges it.
