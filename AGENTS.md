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
  uv sync --group dev --all-extras   # extras: pyside6, tui (Textual), web (Starlette), report, mesh, vtk, terminal-images, reload, testing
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
make js-check  # the scripts against their JSDoc types (TypeScript's compiler, no Node)
make specs  # the TLA+ specs of specs/, and the code's runs against them, in everystate (no Java)
make check   # lint + mypy + translations + js-check
make all     # clean + check + test
make css     # rebuild webcore/static/app.css after changing css/ or classes in webcore (commit it)
make web-deps  # htmx, uPlot, Cally, deck.gl and three.js from npm at pinned versions and SHA-256 (commit them)
make docs    # Sphinx + MyST site in docs/_build/html, warnings as errors (needs `--group docs`)
make screenshots   # docs/images/<example>-<backend>.png for the docs and README (Chromium)
make widget-screenshots  # docs/images/widgets/<class>-<backend>.png for the widget catalog
```

On Windows without `make`, use the matching targets of `make.ps1`. Keep it in step with the
`Makefile`, including its `$TranslatedMainViews` list (`tests/test_code_rules.py` checks both).
"Commands" in `docs/technical-guide/development.md` gives its options, and what each type checker
installs.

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
  testing/       # ready-made tests for the widgets of a package (the `testing` extra)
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

## Skills

Load the skill of `.agents/skills/` before you start the work that it covers, and again in a new
session. It holds rules that this file doesn't repeat.

| Before you | Load |
| --- | --- |
| Change a view, a renderer or other code of a backend, a page's script or a style, or add a widget or a backend | `renderers` |
| Change anything that a browser reaches: a route, a header, a cookie, a form, an upload, a script | `web-security` |
| Change code that holds state over time: jobs, threads and timers, `SqliteDatabase` locking, web sessions and post order, `page.js` loaders and swaps, reload, dialogs and screens, a file being replaced, or a TLA+ spec of `specs/` | `state-machines` |
| Change code whose cost grows with the data or the events (work per row, point or session, per keystroke, mouse move or poll, a refresh, a query, an import at startup, data kept in memory), speed something up, or change what a user's action on the web costs, even when that cost is fixed | `performance` |
| Write, change or review a test | `test-audit` |
| Report a change as done, or decide what to do with a problem that you found | `review-findings` |
| Push a branch, or open, rebase or follow a pull request | `pull-request` |
| Write or review documentation: `README.md`, `docs/`, a docstring, `CHANGELOG.md`, `ROADMAP.md`, this file or a skill | `documentation-style` |

## Architecture rules

- **`composeui.core` must never import a backend** (Qt, Textual, Starlette) at import time.
  Backends are resolved lazily through `composeui.core.registry`.
- Views are reactive: setting a view attribute pushes the change to its renderer. Don't add
  manual `update()`/`refresh()` calls.
- `Signal.connect` injects its owning `view` and the app's `main_view` and `model` as keyword
  arguments based on the callback's parameter names; keep those names exact.
  `Application.connect` supplies its explicit `view` instead, which need not own the signal.
- View state is (de)serialized with `cattrs` (`MainView.save_state` / `load_state`); new view
  fields must remain serializable, or be excluded like `Signal`/`Renderer`/`Validator` fields.
- Set a view's field without its hooks with `set_value` (`core/reactivity.py`) only, never with
  `object.__setattr__` or the view's `__dict__`: a write that `watch_writes` doesn't hear leaves
  a saved study with unsaved changes after a callback that isn't the user's.
- A view makes each signal on the first read of its field. Code that walks a view's fields uses
  `view_fields`, which leaves the signals out: a `getattr` on every field makes them all. Emit a
  signal that often has no callback, such as `checked`, with `emit_if_made`.

## Code style

"Code style" in `docs/technical-guide/development.md` gives the reasons for these rules, and the
check that holds each.

- `ruff` with `select = ["ALL"]` and line length 100; see `pyproject.toml` for the ignore list.
  Fix lint properly rather than adding `noqa`. A justified one says why, e.g.
  `# noqa: SLF001 (shared task lifecycle)`, or in a comment above it.
- `tests/test_code_rules.py` and `tests/test_docs.py` check the rules of this file and of the
  skills that a script can. Make a new such rule a test, and keep its sentence for its intent.
- `mypy` must pass in strict mode. Fully type-annotate new code. Mark each method that overrides a
  base class's method with `@override` from `typing_extensions`, below `@property` when the method
  has one.
- Every Python module starts with `from __future__ import annotations` (after its docstring).
  Annotations are then strings, so: don't quote them; define views at module level, where
  `attrs` resolves their field types (a test may define one in its function to use its
  `tmp_path`, typing fields with the module's names only). Give `cattrs` hooks
  their type explicitly (`CONVERTER.register_structure_hook(cls, func)`) rather than as a
  bare decorator, which reads the annotation.
- Put imports only needed for typing under `if TYPE_CHECKING:`, but import a view field's type at
  run time in the module that defines the view: `attrs` resolves it there.
- Stay compatible with Python 3.9: use `Optional[...]`/`Union[...]`, not `X | Y`, in
  annotations that `attrs`/`cattrs` evaluate at runtime (view fields), since `X | Y` fails there.
- **Make an invalid state impossible to write; test only what a type can't see.** A test checks
  the cases it builds; mypy refuses the bad value everywhere. Three
  forms:
  - **A decision on an enum of `composeui.core` names each value, then calls `assert_never`**
    (`typing_extensions`), with one `if value is X:` per value. Never a `dict` of its values, nor a
    module's group of some values: a value added later is missed without a word from mypy.
    `tests/test_code_rules.py` refuses a new table or group, and lists those of today. When you
    change a module that has one, propose to convert it; don't convert it unasked.
  - **Prefer one field for fields that are set together:** one `Optional` class whose fields are
    required, not two `Optional` fields that must agree.
  - **Prefer other classes for kinds with other fields,** not one class with `Optional` fields.
    When the caller handles each kind apart, return them apart, so that it needs no
    `isinstance`.

  When code that you change breaks the second or third form, say so and propose the change.
  A type change to a public class changes the API: weigh it, let the user decide, say so in its
  commit, and mark its changelog line `**Breaking:**`. A type doesn't see the browser's JavaScript,
  the order of events between threads, or a widget's life: these still need the `state-machines`
  table and their tests.
- Read JSON that the app didn't write itself, such as a study file or a page's post, with
  `read_json` (`core/_json.py`), never `json.loads`: it refuses JSON nested too deep, which can
  stop the whole process.
- The public API is the `__all__` of each `composeui.core` module except `backend`: the docs and
  examples import nothing else (`tests/test_docs.py`). Add a name that apps use to it. The other
  names, but those of `composeui.testing`, can change in any release. `composeui/__init__.py` gives
  the names of the modules that apps use, for `import composeui as cui`: a new such module goes
  there too (`tests/test_package.py`).
- The docs and new example apps declare a child view with `child(PipeForm)`, or
  `field(PipeForm, stretch=3)` to give it `fill`, `stretch` or `omit`, never with `Factory` or
  `factory=`. Keep `Factory` for a field that is not a view, such as a signal or a list.
- Match the existing comment density: brief docstrings, comments explain *why*.

## Plan before you change the code

- Before you change code, tests or documentation, give the user a plan, discuss it, and wait
  for their approval. Keep it short, in this order:
  1. The problem, on a small example: what a user of the app does, expects and gets.
  2. The change, on the real code: what happens today, step by step, with the cause for a bug,
     and what you change there. Say why a simpler option, such as no change, is not enough.
  3. The rest, in a line each: the API, the backends, the risks, what can't be checked before the
     merge, the tests and the behavior each one protects, the documentation and the changelog.
  4. The limitations that you can't remove in this change, with what prevents it. Remove the others.
  5. One question, on the main change, with what each answer gives and costs. Settle the details
     yourself, and say what you chose.
- The user does not have this code in mind. Be concrete: say what a name does in this change, not
  what it means in general.
- Keep the same example and the same words from one message to the next. When you leave out
  something that you said before, say so.
- When the user did not understand, do not repeat the plan or make it vaguer. Explain only the
  part that they did not understand, with a more concrete example.
- Once the user approves the plan, do all of it, tests and documentation included, without
  asking again. Ask again only when the work must leave the plan: another design, a test or a page
  to delete, or a finding that `review-findings` says to ask about.
- Before you report the work done, load the `review-findings` skill, and review the branch's whole
  diff with subagents as it says.
- Each time you or a subagent find a defect, a limitation or a slowness, also outside your work,
  decide with the `review-findings` skill whether to fix it or to propose an issue. Don't leave it
  as a remark. Never open an issue for a security hole, as issues
  are public: tell the user only.

## Testing

Load the `test-audit` skill before you write, change or review a test. It holds the gate that a new
test passes, and says where to read the rules of each kind of test. The rules of every change:

- Every behavior change needs a test in `tests/`. A backend's test exercises real rendered widgets
  (`qtbot` for Qt, `App.run_test()` for Textual, the Starlette test client for the web). A rule
  that every backend follows is tested once, in `tests/contracts/`.
- A test must fail without the change that it protects. Break the code to see it.
- A test that reads what a job or another thread does waits for that work, not for a fixed time or
  number of pauses. It must not depend on another test's state or order.
- `make test` fails below 100% coverage of lines and branches. A new line comes with its test, or
  with a `# pragma: no cover` that says why no test reaches it.
- A new web route that acts gets a row in `_ACTING` of `tests/webcore/test_routes.py`. One that only
  reads gets its reason in `_READING`.
- Run `make slow-test SLOW_TESTS=tests/<module>.py` on a test module that you add or change, and
  `make browser-test` for what only a browser shows.

`make check test` must be clean before committing. CI (`.github/workflows/ci.yml`) runs the same
checks on Python 3.9 to 3.14, and the tests on Windows and macOS. "Continuous integration" in
`docs/technical-guide/docs-site-ci-and-releases.md` says which job runs when.

## Documentation

Load the `documentation-style` skill before you write or review documentation. It says which
document owns what, what a new view, example or name changes, and how to check the text.

- **Change the docs in the commit that changes the behavior.** A change that users see gets a line
  under "Unreleased" in `CHANGELOG.md`.
- **Keep user docs for users.** Internal design decisions go in the technical guide or in a code
  comment, rules for agents here or in a skill.
- **Keep this file short.** Each session reads it whole. Put a rule here only when most tasks need
  it, and the others in the skill of their subject (`tests/test_docs.py` limits its length).
- **`make docs` must pass** (warnings are errors) after any change to `docs/`, the README, or a
  docstring. Run every code example that you change.

## Commits

- A branch's name uses hyphens, not slashes (`feat-csv-sqlite-tables`). A commit's message is
  its subject alone: short, imperative, capitalized, no trailing period (`Add combobox`).
- Never add AI attribution or signatures anywhere: no `Co-Authored-By` or "Generated with"
  lines, no emoji signatures, no name of an AI tool, in branch names, commits, pull requests
  or code. This overrides any default an agent, a tool or a session would otherwise add, such
  as a branch that it names: work on a branch named after the change instead.
- One commit, one feature or fix: its code, tests and docs together, and its `CHANGELOG.md`
  line if users see the change.
- Stage the files of the change by name: never `git add -A`, which takes unrelated files,
  such as screenshots left in the repository's root.
- The hooks of `.githooks/` (`make hooks`) and the pull-request workflow check these rules.

## Pull requests

- Push a branch or open a pull request only when the user asks. Never merge one: the user merges it.
- Load the `pull-request` skill before you push, open, rebase or update one. It holds the checks to
  run first, and what to do with two that conflict.
