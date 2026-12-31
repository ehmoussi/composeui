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

## Skills

Load the skill of `.agents/skills/` before you start the work that it covers, and again in a new
session. It holds rules that this file doesn't repeat.

| Before you | Load |
| --- | --- |
| Change a view, a renderer, a page's script or a style, or add a widget or a backend | `renderers` |
| Change anything that a browser reaches: a route, a header, a cookie, a form, an upload, a script | `web-security` |
| Change code that holds state over time: jobs, threads and timers, `SqliteDatabase` locking, web sessions and post order, `page.js` loaders and swaps, reload, dialogs and screens, a file being replaced, or a TLA+ spec of `specs/` | `state-machines` |
| Change code whose cost grows with the data or the events (work per row, point or session, per keystroke, mouse move or poll, a refresh, a query, an import at startup, data kept in memory), speed something up, or change what a user's action on the web costs, even when that cost is fixed | `performance` |
| Write, change or review a test | `test-audit` |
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

## Code style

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
  the cases it builds; mypy refuses the bad value everywhere. "Code style" in
  `docs/technical-guide/development.md` gives the reasons. Three forms:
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
- The public API is the `__all__` of each `composeui.core` module: the docs and examples import
  nothing else (`tests/test_docs.py`). Add a name that apps use to it. The other names can change in
  any release. `composeui/__init__.py` gives the names of the modules that apps use, for
  `import composeui as cui`: a new such module goes there too (`tests/test_package.py`).
- The docs and new example apps declare a child view with `child(PipeForm)`, or
  `attrs.field(default=child(PipeForm), metadata=...)`, never with `Factory` or `factory=`. Keep
  `Factory` for a field that is not a view, such as a signal or a list.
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
  to delete, or a finding that "Handle a finding" says to ask about.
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
- Check each finding yourself, in the code: a subagent can be wrong. Reject one only when it is
  false. Then handle it as "Handle a finding" says.
- Review at most twice. The first review reads the whole diff. Start the second one only when a fix
  changes behavior or adds code. It reads those fixes only, with the subagents whose skill they
  concern. After it, check your fixes yourself. Start a subagent again only for the fix of a finding
  that is severe or not rare.
- Report which subagents ran, what you fixed, which findings you rejected as false, with the reason,
  and which ones you propose as an issue.

### Handle a finding

A finding is a defect, a limitation or a slowness that you or a subagent found, also when your work
has nothing to do with it. On the web, a gap in speed with an app made with FastAPI and React is
one too.

- **Fix it** when the fix is small. Fix it too when your change made the problem or made it worse,
  unless the problem is both rare and not severe. A fix is small when it changes a few lines, in a
  file that the change already touches, without a change of the API. The fix of a problem that was
  there before gets a commit of its own. Ask the user first only when the fix has a tradeoff, such
  as a change of the API, a behavior lost or something else made slower, when something prevents it,
  or when another rule or a skill says to propose it first.
- **Else propose an issue,** with your advice. The user decides.
- **Rare** means that real use needs several coincidences to meet it, such as two clicks 5 ms apart
  while the network fails, or that you found no real use that meets it. One credible situation, such
  as a network that fails or a large table, is not rare. Nor is a broken rule of this file or of a
  skill, a text that no longer matches the code, or a test that fails by chance: CI runs it each
  time. When you hesitate, it is not rare.
- **Severe** means lost data, a security hole, a wrong result that nothing signals, or an app that
  stops or stays blocked.
- **Only suspected:** check it. When the check is long and the problem isn't in your change, propose
  an issue that says what to check. Don't change code before the check.
- Ask at once when the answer can change the design. Keep the other questions, and the issues to
  open, for one list, after the last review and before the full test run. Open the issues once the
  user agrees.
- Never open an issue for a security hole: issues are public. Tell the user only.

### Label an issue

An issue for a finding holds what a user does to meet it, its likelihood and severity, its cause in
the code and what a fix needs. Search the open issues and "Known problems" in `ROADMAP.md` first.
When the problem is already there, propose what to add, and open nothing. Give an issue these
labels:

- **Its kind:** `bug`, `enhancement`, `performance`, `documentation` or `tests`.
- **Its part:** one or more of `core`, `qt`, `textual` and `web`.
- **Its likelihood:** `common` when normal use meets it, `occasional` when it needs a particular but
  credible situation, such as a network that fails, or `rare`.
- **Its severity:** `severe`, or no label.
- **Its origin:** `found in review`, for one that an agent found and no user reported.

## Testing

Load the `test-audit` skill before you write, change or review a test. It holds the gate that a new
test passes, and says where to read the rules of each kind of test. The rules of every change:

- Every behavior change needs a test in `tests/`. A backend's test exercises real rendered widgets
  (`qtbot` for Qt, `App.run_test()` for Textual, the Starlette test client for the web). A rule
  that every backend follows is tested once, in `tests/contracts/`.
- A test must fail without the change that it protects. Break the code to see it.
- A test waits for the work that it reads, such as a job, never for a fixed time or number of
  pauses. It must not depend on another test's state or order.
- `make test` fails below 100% coverage of lines and branches. A new line comes with its test, or
  with a `# pragma: no cover` that says why no test reaches it.
- A new web route gets a row in `_ACTING`, or its reason in `_READING`
  (`tests/webcore/test_routes.py`).
- Run `make slow-test SLOW_TESTS=tests/<module>.py` on a test module that you add or change, and
  `make browser-test` for what only a browser shows.

`make check test` must be clean before committing. CI (`.github/workflows/ci.yml`) runs the same
checks on Python 3.9 to 3.14, and the tests on Windows and macOS. "Continuous integration" in
`docs/technical-guide/docs-site-ci-and-releases.md` says which job runs when.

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
  changes. Once the other merges, rebase only your commits on `origin/main` and push, but only when
  needed: yours conflicts with `main`, its CI isn't green, or `main` got something else that its CI
  didn't test. A needless push runs the whole CI again. If the other closes without a merge, always
  rebase: yours would bring its commits. Then take yours out of draft.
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
