# Audit existing tests

How to find tests of low value, prove it, and remove them. The gate for a new test, the junk
patterns and the validation steps are in the [skill](SKILL.md): an audit uses them too.
Aim for confidence, not for a number of deletions.

## Value bar

Tests justify their maintenance cost by protecting behavior, a credible
regression, or an independently meaningful contract. In an audit, an existing
test that must change for behavior-preserving source reorganization is suspect,
not automatically deletable; the authoring gate still rejects new ones.

Before judging a candidate, read the complete test and production owner, its entry point, callers,
callees, sibling backend implementations, overlapping tests (including the examples in
`src/examples/` the tests drive), and relevant `git log -p` history. Read `AGENTS.md`, the
`renderers` skill for a backend's test and, for web work, the [web backend
design](../../../docs/technical-guide/web-backend.md) first, and its page on the subject of the
test, such as [sessions](../../../docs/technical-guide/web-sessions.md). When the test claims
toolkit-backed behavior (Qt signals, Textual message ordering, htmx swap semantics, cattrs hooks),
inspect the dependency source or types under `.venv/` directly.

## Discovery

Keep discovery read-only and report evidence before editing. For broad scope,
split discovery into lanes (parallel agents only when the user asks for them):

- core (`src/composeui/core/`, `tests/test_view_state.py`,
  `tests/test_validation.py`, `tests/test_renderer_registry.py`);
- Qt (`src/composeui/qtcore/`, `tests/qtcore/`,
  `tests/test_translated_app.py`, `tests/test_statusbar_thread_safety.py`);
- Textual (`src/composeui/textualcore/`, `tests/textualcore/`);
- web (`src/composeui/webcore/`, `tests/webcore/`, and
  `tests/test_browser.py` for the scripts in `webcore/static/` and htmx behavior);
- a cross-cutting pattern sweep (same contract asserted in several backends,
  examples used as fixtures, coverage-only tests).

Use `make test` coverage output (`--cov-report=term-missing`) to find untested
renderer branches, but never write a test just to cover a line. Outside
campaign mode, prefer a few high-confidence candidates over a large speculative
inventory. Hunt for the [junk patterns](SKILL.md#junk-patterns).

## Retention bar

Keep a test when it independently enforces a public view API, the renderer
contract (`render`, `refresh_attribute`, `_refresh_dispatcher`),
`Signal`/`Application.connect` keyword injection (`view`, `main_view`, `model`),
saved-state format and `load_state` compatibility, field exclusion from state
(`Signal`/`Renderer`/`Validator`), backend registration, thread safety, HTML
escaping or other web security, Python 3.9 compatibility, or an architecture
rule from `AGENTS.md` or the `renderers` skill. Also keep:

- call ordering when order is observable behavior (e.g. editing-finished fires
  once, after the value is applied);
- regressions with a credible failure mode;
- source or import inspection when it is the cheapest independent guard, such
  as `test_importing_the_core_does_not_import_any_backend_toolkit`: it fails
  when the contract changes and survives an identifier-only refactor;
- cross-backend consistency checks derived from live data, such as
  `test_every_backend_registers_the_same_renderer_keys_except_graphical_views` (it compares the
  backends' `RENDERERS` to each other rather than to a copied list);
- a retained test that fails on the baseline: treat it as a possible product
  bug, reproduce it, and repair the owner rather than deleting it.

Static or slow is not a deletion reason. A test that resembles implementation
may still be the independent contract; prove otherwise before removing it.

## Candidate evidence

Record every field below before editing. A missing field means the candidate is
not ready for deletion:

- exact test name and location (`tests/<file>.py::<test>`);
- what failure it can actually detect;
- non-test callers of the covered production or support seam;
- stronger remaining owner-boundary proof, or why no proof is needed;
- relevant history (`git log -L` / `git log -S`) and the reason the test or seam
  exists;
- production or test-support deletion unlocked;
- risk and the focused validation command.

## Edit shape

Choose one coherent owner-boundary batch, usually one backend or one core area.
Delete obsolete test-only exports, globals, wrappers, and dead production paths
instead of preserving aliases. Move retained regressions to their canonical
owners (core behavior to core tests, renderer behavior to that backend's file).
Consolidate repeated per-backend assertions into one core test or one
parametrized test.

Prefer net-negative production LOC. Do not add replacement tests that restate
the same implementation, and do not convert uncertain candidates into cleanup
to increase deletion counts. Keep `ruff` (`select = ["ALL"]`) and `mypy` clean
without new `noqa`; tests stay fully annotated.

## Campaign mode

Campaign mode sweeps every test owned by one backend or core area in a single
pass. Before starting, list every test in scope with a one-line verdict (keep,
rewrite at owner boundary, merge into parametrized case, delete) plus its
evidence fields, and get the user's go-ahead on that inventory before editing.
Land the campaign as several focused commits (deletions, consolidations,
rewrites), each passing validation on its own.

## Landing and continuation

Commit, push, or open a PR only when authorized. Follow the commit rules in
`AGENTS.md` (short imperative capitalized subject, one focused change per
commit). Land one coherent batch at a time; after landing, refresh from the
current branch and rerun read-only discovery for the next high-confidence batch.

## Handoff

Report:

- root cause and removed low-value categories;
- production owner simplifications;
- retained false positives and why they remain valuable;
- focused and full proof actually run, with coverage before and after;
- production versus test LOC;
- commit or PR state;
- named follow-ups.
