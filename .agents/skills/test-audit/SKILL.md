---
name: test-audit
description: "Invoke whenever writing, changing, reviewing, or sweeping ComposeUI tests, Hypothesis property tests included. Authoring gate for new tests plus audit workflow for low-value, implementation-coupled, or duplicative tests and the test-only production seams they demand."
---

# Test Audit

Every new or changed test passes the gate below when you write it. Read the file of the task too:

- **[browser-tests.md](browser-tests.md)** before you write or change a test of
  `tests/test_browser.py`.
- **[property-tests.md](property-tests.md)** before you write or change a Hypothesis test, or when
  two implementations must agree.
- **[audit.md](audit.md)** to look for tests to remove or merge: tests that re-assert the source,
  duplicate a stronger proof, couple behavior to the implementation, or keep code that only tests
  use. Its campaign mode covers a whole backend or core area.

The repo's own rules are in the technical guide, in the ["Tests"
section](../../../docs/technical-guide/development.md#tests). Read there the part that you need:

- "Where a test goes": the folders, `tests/contracts/` and its drivers, a new view, a new web route,
  an optional extra, `httpx2`.
- "Run the tests": one file, `make slow-test`, `make mesh-test`, a test that hangs, mypy in a test.
- "Tests of threads and timers": what to wait for, and how to fix a flaky test. "Waiting for work on
  another thread", below, says more.
- "Growth and property-based tests": when a speed-up needs a test. The `performance` skill ("Test")
  says how to write it.
- "Coverage": 100% of lines and branches, and how to mark a line that no test reaches.

## Authoring gate

Before adding any test, answer six questions; a missing answer means do not
add it yet:

1. What observable behavior, invariant, or independent contract does it protect?
2. What credible regression makes it fail?
3. Why does existing coverage not already catch that failure? Each contract has
   one primary test owner at the strongest boundary; another layer needs its
   own distinct risk, such as a toolkit event, threading, or HTTP round-trip
   failure the owner cannot reach. Prefer extending a `pytest.mark.parametrize`
   case or shared fixture (e.g. the `app`/`client`/`rows` fixtures in
   `tests/webcore/conftest.py`) over a near-duplicate test; consolidate
   duplicated setup in the same change.
4. Does it need a production seam (public helper, flag, wrapper, injection hook,
   extra `RENDERERS` entry) that no production caller needs? If yes, move the
   test to the real boundary instead.
5. If timing matters, how does it prove the intended overlap or event ordering
   occurred? A final result alone does not prove that a reader waited, a timer
   found a lock held, or a second cancel arrived during cleanup.
6. Can a type make the failure impossible to write? An enum value left out of a
   renderer, two `Optional` fields that must agree, a field that one kind of
   object never has: change the type (`AGENTS.md`, "Code style"), and let mypy
   refuse it. Write a test only for what the type can't see, such as the
   browser, the order of events, or a widget's life.

Then check the test against every [junk pattern](#junk-patterns); a match fails
the gate unless the [retention bar](audit.md#retention-bar) names the contract it
independently guards. A test that would break under behavior-preserving
refactoring is asserting implementation, not behavior; rewrite it at the
owning boundary before landing it.

The owning boundary in ComposeUI is usually a real rendered widget: set a view
attribute and assert on the toolkit widget, or drive the widget and assert on
the view or a `Signal` callback. Use `qtbot` for Qt, `App.run_test()` with the
pilot for Textual, and the Starlette `TestClient` for web. Pure core behavior
(`Signal` injection, validators, `save_state`/`load_state`, registry) is owned
by core tests with no backend. What happens only once a response reaches a real
page is owned by Playwright in `tests/test_browser.py`; see
[Browser tests](browser-tests.md).

When a view accepts values from a dependency, include a representative runtime
type that dependency produces, not only built-in equivalents. For example, use
a NumPy scalar for a number read from pandas. Exercise it through the real
rendered widget, preferably by extending an existing test. Choose types with a
credible behavioral difference; do not test every type combination.

Bug regression tests must fail on the pre-fix code for the intended reason and
pass after the owner-boundary repair. A regression test that never demonstrably
failed proves the mock, not the fix. One regression at the owner boundary
covers the bug; do not replay the same scenario in every backend unless each
backend has its own renderer code path for it.

## Waiting for work on another thread

A test that reads what another thread does must wait for that thread, not for
time. A fixed wait (a count of `pilot.pause()` calls, one `pilot.pause(0.05)`,
or a `qtbot.wait(ms)`) passes on a fast machine and fails on a slow CI runner
(Windows with Python 3.9 is the slowest), as
`test_save_file_action_saves_under_the_extension_the_name_lacks` did. Wait on
the work itself:

- **Textual's file actions** (Open, Save, Save As, `PickFileAction`) run on a
  worker thread (`_ComposeUIApp.trigger`). After the picker closes, call
  `await app.workers.wait_for_complete()`, then one `await pilot.pause()` for
  what the worker hands back to the app's thread (`call_from_thread`).
- **Jobs** (`Task`, `MainView.jobs`): call `main_view.jobs.wait()` before reading
  their results.
- **Qt:** use `qtbot.waitUntil(...)` or `qtbot.waitSignal(...)` on the state or
  signal that the work ends with.
- **Web jobs:** read the views only after a request. A job hands its result to
  the session in its own thread, under the session's lock, and the reactive
  methods run there. A flag such as `has_result` or `jobs.is_running` changes
  before they end. Poll `GET /_composeui/jobs` until the state the test asserts arrives, or
  send one more request once the flag is set: it takes the lock after the
  callback is over. A web test of a dashboard example, since removed, read a summary still
  empty on Windows with Python 3.9.
- **A value that later work replaces,** such as a repeating task's result: a wait for it
  misses it once the next run is quicker than the test. Hold the next run with an event
  until the test has read the value. On Windows, a test waited for a result that the next run
  replaced 0.05 s later:
  `test_a_repeating_task_runs_again_and_keeps_its_result_until_the_next_run`.
- **Without such a hook,** pause in a bounded loop until the state the test reads
  arrives, then assert it: `for _ in range(100): await pilot.pause(0.05)`, with a
  `break` once it is there, as the Textual tests of a sorting job do.
- **Work that outlives the call the test waits for.** A canceled load, a cleanup,
  or a replaced upload can end after the session, job, or request that started it.
  When the test reads what that work records, wait for that work too.
  `test_the_load_stops_when_its_last_session_cancels_and_the_next_one_loads_again`
  joined its session's thread, then read the canceled load's record before the load
  ended. Slow that work down (validation step 3) to show that the test waits for it.

A fixed pause is fine only for work on the app's own thread, such as a screen
pushed. Even there, a slow runner can need more pauses than a fast one: when a
test fails on CI only, use a bounded loop. When a test reads a file, a model, or
a view that an action changes, find out first which thread the action runs on.
Wait on the state that the test reads, not on a flag set before it: a task's
`has_result` is set before its reactive methods fill the views.

Polling proves eventual completion, not overlap. To test a race, hold the
required state with events or barriers, verify it was reached, then trigger
the competing event. A sleep or a fixed count of event-loop turns is not
evidence that the state was reached. Use bounded waits to fail if work stalls,
not to arrange its order. Release gates and wait for workers and tasks in
`finally`, even when an assertion fails.

Start order is not arrival order. Two jobs or threads started one after the
other can reach a shared lock, queue, or limit in either order. When the test's
expectations depend on that order, start the next one only once the test has
seen the previous one arrive: its place reported, its block entered.
`test_jobs_past_the_limit_wait_and_take_the_slots_in_the_order_they_came`
started two jobs back to back and waited for `entered == ["a", "b"]`: it
passed 50 runs, but would time out whenever `b` came first.

Coverage of a waiting, cancellation, or cleanup path needs a test that
explicitly exercises it. A normal download may cover the reader's wait only
when its writer happens to fall behind. Check platform skips too: a POSIX-only
test cannot guarantee coverage of shared code on Windows.
A branch reached only in a state that the test can't see, such as a job waiting
in line without reporting it, is covered only when the scheduler happens to
reach it. Make the state visible to the test, or remove the branch: `JobSlots`
gives a job without `on_wait` a function that does nothing, not `None`.

## Junk patterns

The authoring gate rejects a new test that
matches one, and an audit hunts for existing tests that do.

- assertion-free coverage probes (render a view, assert nothing about the widget);
- self-comparisons and identity copiers (set a view attribute, read the same
  attribute back without going through the widget);
- copied inventories: hardcoded lists of `RENDERERS` keys, `_refresh_dispatcher`
  attribute names, `RendererType`'s backends, or view field names;
- exact source, import, or string greps, including whole-HTML snapshot matches
  where a targeted fragment or attribute check is the real contract;
- private predicate or call-shape tests (`_refresh_*` handlers,
  web `_dirty` bookkeeping) duplicated by a real widget or request test;
- duplicate invocations of the same contract across Qt, Textual and web tests
  when the behavior lives in `composeui.core`;
- backend-local replays of shared core helpers (validation, signal injection,
  cattrs hooks) that core tests already own;
- tests whose only purpose is preserving test-only exports, globals, or wrappers;
- dead production code whose only callers are tests;
- expected values produced by the renderer or helper under test (e.g. comparing
  the response to another call of the same `render`);
- mocks that implement the asserted behavior: a fake widget, a `MagicMock`
  renderer, or a patched `Signal.emit` standing in for the real toolkit path, or
  one identical mock standing in for different backends;
- fixed pauses (`pilot.pause()` counts, `qtbot.wait(ms)`, `time.sleep`) before
  reading what a worker thread or a job does: wait on the work instead (see
  [Waiting for work on another thread](#waiting-for-work-on-another-thread));
- threads or jobs started back to back whose expected order is the start order
  (see [Waiting for work on another thread](#waiting-for-work-on-another-thread));
- a fake that several threads call at once and that hands out values or records
  them by the order of the calls (a shared iterator, counter or list): each call
  decides by its own input (see the `state-machines` skill, "Prove it");
- fixtures that supply the event ordering the toolkit should produce, such as
  calling the view-side handler directly instead of typing into the widget, or
  state persistence asserted against a file `save_state` never writes;
- capability tests that restate declared values (`_renderer_key`, field
  defaults, `attrs` metadata) instead of exercising the rendering or
  serialization they promise;
- negative controls that pass for an unrelated reason, such as a `None` renderer
  because the backend never registered the key, or a 400 from a different guard
  in `webcore/routes.py`;
- names or fixtures that promise more than the input exercises, such as a
  "round-trips" test that only checks one direction;
- property tests whose expected value repeats the code's own formula, or whose
  inputs never reach the case their name promises (a cut drawn past the end of
  the text);
- `reject()` or `assume` for any error, rather than the one refusal the test
  expects;
- browser tests that pass despite unhandled JavaScript errors;
- browser tests that re-check markup a `TestClient` test can see, wait with
  fixed sleeps, locate by `cui-<number>` ids, or set values through `page.evaluate`
  instead of typing (see [Browser tests](browser-tests.md));
- assertions of an invariant that a type already holds, such as a field checked
  for `None` on a class where it can't be `None`, or a test that each enum value
  has an entry in a renderer's table that a function with `assert_never` could
  replace.

## Types on each Python version

The lock gives each Python version its own packages, and CI runs `mypy` on each: a test
that `make mypy` passes on 3.9 can fail on 3.10. The web tests' client runs on `httpx2` from
Python 3.11 and on `httpx` before, whose types differ: on 3.10, a helper that returns
`client.post(...).text` returns `Any` (`no-any-return`). Type the response, as
`tests/webcore/test_actions.py` does: `response: httpx.Response = client.post(...)`. That
module imports `httpx2 as httpx` under `if sys.version_info >= (3, 11):`, and `httpx` under its
`else:`: `import httpx` alone fails from Python 3.11 on, and `tests/test_code_rules.py` refuses
it. To see what CI sees, run `mypy` in a scratch environment of that version, with the arguments
of `make mypy`:

```bash
UV_PROJECT_ENVIRONMENT=<scratch>/venv310 uv run --python 3.10 --locked --group browser --all-extras mypy ...
```

## Validation

1. Run the smallest owner and sibling tests:
   `QT_QPA_PLATFORM=offscreen uv run pytest tests/<file>.py -k <filter>`.
2. For deleted tests, confirm the contract is still owned: run the remaining
   owner test, and temporarily break the production code to show it fails;
   revert the break before continuing.
3. For a test that reads what a worker thread or a job does, slow that work
   down: a temporary `time.sleep(0.5)` in the production code it runs, such as
   `MainView.save_state`. The test must still pass; a test that waits on time
   fails. Revert the delay before continuing. `make slow-test SLOW_TESTS=<module>`
   makes the test's steps, the threads and the Textual timers late in turn, without
   an edit.
4. For changed concurrency tests, temporarily break the protected waiting,
   cancellation, or locking behavior and verify that the test fails for that
   reason. Restore the code. Repeat the affected test group several times
   with separate coverage data: each run must pass and cover the protected
   lines and branches. Do not combine repeats to reach the coverage threshold
   or use retries to hide a failure. Repetition supplements explicit event
   ordering; it does not replace it. Check the relevant supported Python
   versions and platforms, and report any that could not be run.
5. For a property test, break each part of the code it checks, one at a time.
   Run it a few times without saved inputs (`rm -rf .hypothesis`), and once with
   `CI=true`, and count how often it fails. Narrow its inputs, raise its
   `max_examples`, or pin the case with `@example` until it fails each time.
   Revert each break.
6. Run `make lint`, then `git diff --check`.
7. Run `make mypy`, then the full `make test` (CI runs the same checks, but run them first).
   Compare coverage against the baseline run and explain any drop.
   When browser tests, the scripts in `webcore/static/` or the markup they rely on changed,
   also run `make browser-test` (once: `uv run --group browser playwright install
   chromium`) and check they passed rather than skipped; `make test` excludes them.
8. Inspect `git diff --numstat`; report production/examples separately from
   tests and test support.
9. After final audit edits, run the `code-review` skill on the diff.
