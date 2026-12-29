---
name: performance
description: "Use before writing, changing or reviewing ComposeUI code whose cost grows with the data or the events: work per row, cell, point, node, file or session; work per keystroke, mouse move, scroll, timer or poll; a renderer's refresh; a job; a query; an import at startup; data kept in memory. Also before changing what a user's action on the web costs, even when that cost is fixed: a request, what the server sends, or what the page does without a request. Also before proposing, reviewing or testing a speed-up or a memory saving."
---

# Performance

ComposeUI apps show large data: tables of a million rows, charts of 200,000 points, meshes,
web sessions by the dozen. Code that is fast on the tests' 10 rows can take seconds there, and
nothing in the tests shows it. Ruff's `PERF` rules find a few local patterns, not the cost of an
algorithm.

A speed-up has a cost too: more code, more branches to cover, more cases to keep right. Find
where the time goes before you change code, and keep a change only when a measurement shows a
clear gain on a size that apps reach.

## The goal on the web

The reference for a web app made with ComposeUI is the same app written by hand with FastAPI and
React. Choosing ComposeUI should cost as little speed and memory as possible.

- **Compare with that app, not with "fast enough".** Ask what the hand-written app does for the
  same action. What does it compute on the server? What does it send? What does the browser do
  without a request?
- **A gap is a loss to reduce.** Find its cause. If the change doesn't close the gap, propose an
  issue, as "Report a slowness noticed in passing" says. Don't dismiss the gap because the page
  feels responsive.
- **Compare the same work.** Use the same data, the same features and the same machine. Measure
  what the user waits for, the bytes sent, and the server's CPU time and memory per session.
- **Give numbers only for what you measured.** `benchmarks/twins/` has no FastAPI and React app
  yet. Without one to measure, compare the steps of each app, and say that you didn't time them.
- **Close the gap in ComposeUI, not in the app.** The app needs no JavaScript of its own. Prefer
  a behavior that the app declares in Python and that the page runs without a request.
- **The goal doesn't replace the other rules.** A speed-up still needs a measured gain at a size
  that apps reach, and keeps the values exact.

## Where the cost comes from

Ask of each piece of code: how many times does it run, and on how much data?

### Work that grows with the data

- **Know the complexity.** A loop over the rows is fine; a loop over the rows inside a loop over
  the rows, the selection or the columns is not. Hidden loops count: `list.index`, `in` or
  `count` on a list, `sorted` in a loop, a `list.pop(0)`, a string built with `+=`.
- **Follow each call inside a loop.** A property or a small helper that builds a list or walks
  a collection is a loop too, and nothing at the call shows it. Called once per item, it makes
  the loop's cost the square of its size. Read it once before the loop, and pass the result.
- **Give each item its part, not the whole.** A function called once per item must not get the
  whole collection and filter it for its item. Group the collection once, by the key that
  the items look up (a `dict` of lists, the largest value per key), and pass each item its
  part.
- **Choose the structure for the lookup.** A `dict` or a `set` to find an item, `bisect` on a
  sorted list, a `deque` for a queue. Build the index once, outside the loop. A field that the
  API keeps as an ordered list, such as a selection or a list of ids, stays a list: for its
  membership tests, build a `set` of it once per pass.
- **Let the data's engine do the work.** A SQL query, a Polars or pandas expression, a NumPy
  operation runs in C over the whole column. A Python loop over a frame's rows converts each
  value to a Python object first. Filter, sort and group in the engine, and bring back only
  the result.
- **Read only what is shown.** A `SourceTableView` reads a window of rows
  (`SOURCE_TABLE_WINDOW`), not the table. A chart's line needs no more points than the screen
  has pixels. Its dots and bars are all drawn: each one is a value that no other stands for. A
  step that reads every row to show 50 rows costs as much as the whole table.
- **Don't copy large data without a need.** Each copy of a list of a million rows costs its
  time and its memory. A view attribute that gets a new list pushes it to the renderer.
- **An action of one session does no work per other session.** A loop over the open sessions,
  with a message or a thread for each, makes the user who acts wait for every idle session.
  Record the change once, such as a counter, and let each session catch up at its own next
  request or poll, as a `shared` database's changes do (#494). Measure at 10, 100 and 1,000
  open sessions.

### Work that runs at each event

- **Count the events.** Typing, a mouse move, a scroll, a resize, a slider's drag send tens of
  events a second. A timer or a poll (the web page's jobs and follow polls) runs for each
  session, all the time.
- **Do at each event only what the event changes.** Prepare the rest once, when its input
  changes, and keep it: a chart's hover points once per drawing, a filter's parsed form once
  per text.
- **Every cache needs its invalidation.** Empty it at the one place where its input changes,
  and test that a change shows. A stale cache is a bug that a speed-up added.
- **Wait for the last of a burst.** For an input that changes quickly, run the work for the
  latest value only: `Task.start_latest` waits `debounce` seconds for a newer call.

### Rendering

- **Set a view attribute once.** Each set pushes the change to its renderer. Build the new
  value, then assign it, rather than change it in a loop.
- **Refresh what changed.** A renderer's handler updates the part of the widget that its
  attribute shows. On the web, a change re-renders the dirty fragments only: keep fragments
  small, so that a small change sends a small response.
- **Give the toolkit few, large operations.** Qt: one model reset rather than a signal per
  cell, one selection range per run of rows rather than per row, one `QtSlot` per signal
  (`_connect` with all its methods). Textual: mount widgets in one call, not one at a time.
  The web: one swap of a fragment, not a request per cell.
- **Count the steps per fragment on the web.** A response of N changed widgets runs N
  renderers' `to_html`: a `Markup.format` and a join per attribute cost more than the text
  they write. Write the common case with one template, and keep the general path for the rest,
  with the same HTML. `Markup.format` escapes each argument, an empty `Markup()` too: a
  template with its optional parts as empty arguments was slower than the join it replaced
  (#491). `Html.format` doesn't escape a `Markup` again: give its template an optional
  attribute as a `Markup` constant, empty or not. Adding a text to a `Markup` with `+`
  escapes the text and makes two `Markup` objects: it took a fifth of a hidden log's render.
- **Keep the part of a fragment that never changes, once the fragment is swapped.** A
  renderer's root attributes, its id and its role, are the same at each swap: keep them from
  the first swap (`_root_attributes`), not from the page's render, which draws every widget once
  and would keep them for each widget of each session.
- **Watch the page's size.** On the web, each response is HTML that the browser parses. A
  table or a list sends its window, not all its rows. The page's scripts in
  `webcore/static/` run in the browser: a loop over the DOM at each event is as costly there.

- **Let a change restyle only what it touches.** On each element added or removed, the browser
  computes styles again. A style rule can make it compute the whole page's: one with `:has()`, then
  a descendant without a name (`.grid:has(.wide) > *`), or a sibling without a name (`* + *`).
  After a `:has()`, a name that each field has, such as `input` or `.checkbox`, makes it compute
  the style of each field. A script can too, such as one that writes the page's `lang` at each
  change, even the same value. The
  cost is in no function of ours, so a profile of the server or of the script doesn't show it. See
  [Styles of the web backend](../../../docs/technical-guide/development.md#styles-of-the-web-backend).

### Threads and jobs

- **Keep the app's thread free.** Work that takes more than about 100 ms goes in a job
  (`Task`, `build_task`): the window stays responsive meanwhile. Load the `state-machines`
  skill before you add one.
- **Hold a lock for the shortest time.** Compute outside the lock, and take it to swap the
  result in. A long lock makes the other sessions or threads wait.
- **A thread is not free.** Starting one per row or per event costs more than the work.

### Memory

- **Count per session.** On the web, each session holds its own views and models. A cost per
  session times the sessions is the server's memory: share read-only data between sessions
  (`shared_data`, a `shared` database).
- **Keep compact forms of large data.** An `array` of integers takes 8 bytes per id, a list of
  Python ints about 36. Keep a frame as a frame, not as a list of rows.
- **Let go of what is gone.** A cache keyed by something that ends, such as a session or a
  file, must drop its entries with it.

### Startup and imports

- **Import heavy modules when they are used.** `composeui.core` imports no backend, and a
  backend loads a renderer's toolkit only when a view needs it, as `maprenderer.py` does. A
  module-level import of NumPy, pandas, VTK or a toolkit adds to every app's start.
  `import composeui` loads each module of `composeui.core` that apps use: a module-level
  import in one of them adds to the start of every app. The frame helpers import Narwhals
  (about 85 ms) in their functions, and `open_csv_url` imports `urllib.request` (about 10 ms):
  `tests/test_package.py` checks both.
- **Do no work at import.** Reading a file or building a large table at module level runs
  before the window shows.

### Input and output

- **One query, not one per row.** Read the rows a window needs in one `SELECT`, with an index
  on the columns that filter or sort. Write many rows in one transaction.
- **Stream large files.** Read and write a large CSV or download in chunks, not in one string.

## Changes that don't pay

- **A gain on one step of a longer operation.** Measure what the user waits for. A table's
  row test made 24 times faster gave 15% on the assignment of `rows` around it.
- **A heuristic for a narrow case.** Conditions that pick a fast path for one shape of input
  are code to keep right for every input. Add one only for a case that apps reach.
- **Code for an input that no caller gives.** A fast path for ids given as a `range`, which no
  source of ComposeUI gives, is dead code.
- **A micro-gain off the hot path.** Code that runs once per click on a few hundred items is
  not worth more lines.
- **A faster wrong answer.** A speed-up keeps the output the same, ties, empty values and
  duplicates included.
- **A count of operations, not a time.** A step that runs in C, such as moving a reference or
  comparing two integers, costs about 100 times less than a step of Python. Half a million
  references that `list.pop(0)` moves take less than a millisecond. Time the work before you
  call a quadratic cost a problem.

## Measure

1. **Find where the time goes.** Profile the slow operation before you guess: `python -m
   cProfile -s cumulative`, `python -X importtime` for a start, `tracemalloc` for memory, the
   browser's tools for the page.
2. **Time it before and after.** In a scratch script, with `timeit` (the shortest of several
   runs), on the code before the change (`git show origin/main:<file>`) and after, with the
   same output.
3. **At the sizes that apps reach,** and at 4 times that size, to see how the cost grows. The
   catalogue of [`earthquakes/application.py`](../../../src/examples/earthquakes/application.py),
   downloaded at its first start, has a million rows. Size every dimension, not only the rows:
   the columns, the selected rows, the styled cells, the expanded details, the children of a view.
   The worst case is often "all": every row selected, every row styled, every column filterable.
4. **The whole operation that the user waits for,** not only the function that changed. For a
   page that updates all the time, count the updates a second that the page shows, not only
   the server's response time: the browser's work, such as drawing a chart again, can cost
   more.
5. **For the browser's work, count elements before you time it.** `_restyled`
   (`tests/test_browser.py`) counts the elements whose style Chromium computes during an action,
   the same on each machine. Compare a small page with one 16 times as large: the count must not
   grow with the page for the same change. To find the cause, record the trace category
   `disabled-by-default-devtools.timeline.invalidationTracking` too: it gives the reason and the
   rules of each restyle.
6. **For an app's speed,** use `benchmarks/` (see its README). The roadmap's budgets are
   measured there, and each result names its commit in `benchmarks/results/`.
7. **With the oldest and the newest locked version of the library that does the work,** such as
   NumPy or VTK. `uv.lock` holds several, one per range of Python versions, and the default
   environment, Python 3.9, gets the oldest. A function can change its algorithm between two
   versions: a gain on one can be a loss on the other. `np.unique` on 386,000
   sorted integers takes 5 ms with NumPy 2.0 and 107 ms with 2.5, which the default environment
   never shows.
8. **Report the numbers** in the pull request: before, after, the size, the machine, the
   library's versions.

## Report a slowness noticed in passing

A slowness that you notice while you work on something else, and that your change doesn't cause, is
a finding. Propose an issue to the user with the label `performance`, the action that is slow, its
time, the size of the page or of the data, and the cause if you know it. Don't leave it as a
remark in a report or a pull request: "any swap costs about 8 ms of style for the whole page" was
noted on 2026-12-06, and nobody looked for its cause until a benchmark measured it three weeks
later.

## Test

A test that compares a time with a fixed limit fails on a slow CI runner (Windows with Python
3.9). Test what does not depend on the machine:

- **How the time grows.** `growth` (`tests/growth.py`) times the work at a size and at 4
  times the size, in turn, and gives the ratio. Work that grows with its size gives about 4,
  with its square about 16: assert `< 8`. Pick a size where the old code is clearly past the
  limit, and check the output in the timed function. Grow each dimension that the work loops
  over, to its worst case: a test with one selected row doesn't see a loop over the selection.
- **Work that must not grow with the size**, such as a window read from a large frame, gives
  about 1. Old code that grows with the size gives about 3.5 at 4 times the size, too close:
  a ratio of 1 measured 2.85 on macOS. Time it at 16 times the size (`factor=16`), where the
  old code gives about 11, and assert `< 6`. `tests/test_code_rules.py` checks that each test
  asserts `growth(...) < <number>`, at a factor of 4 or 16.
- **Runs that the other tests disturb alike.** The other tests' workers interrupt a long run
  more often than a short one, and their load changes from one moment to the next. `growth`
  handles both: don't time the work in a loop of your own. Each timed run calls the work as
  many times as makes it as long as the other size's run, and about 0.2 s or more, much longer than
  the time that another program holds the CPU. The ratio is the median of 7 pairs, a run of
  each size one after the other. Before, it was the ratio of each size's shortest run: a run of
  100 ms could escape the other workers while none of 400 ms did, and work that grows with its
  rows gave 6.5, not 4.
- **The same work in each run.** Prepare, before the first call, the state that each call
  leaves: a first call that finds less to do is shorter than the others, and `growth` sets
  the number of calls of each run from the first ones. A select-all test whose first run
  found no row selected cleared no checks: once another worker slowed one size's first run,
  the test measured a ratio of 8 for work that grows with the rows.
- **A limit far from the new code's ratio.** Measure the new code's ratios idle and with the
  machine loaded: start one Python loop per CPU and half as many more, beside the test. Keep
  its highest ratio about 1.5 times below the limit: that margin keeps the test from failing
  at random. The old code's ratio, idle, must be past the limit by 1.2 times or more: if not,
  time a larger size, or `factor=16`, where the gap widens. The Textual select-all test gives
  up to 4.1 loaded, its old list lookup 7.4 idle: its limit is 6.
- **A flaky growth test, reproduced.** Run the test beside a process that takes its CPU in
  bursts: `taskset` pins both to one CPU, the process at `nice -n -15`. It spins for a burst,
  then sleeps a random gap. Make the gap longer than a small run and shorter than half a large
  one: the small runs then escape the bursts, and the large runs meet two. Show that the test
  fails there, and that the fix passes in the same condition.
- **A count that the cost follows.** When the cost is in a count, test the count: the
  selection ranges that a Qt table holds, the queries that a read sends, the fragments that a
  response holds.
- **Memory.** Measure with `tracemalloc` the allocations of the code under test, filtered by
  their traceback, as `tests/test_source_table.py` does.
- **A cache's correctness.** Change the input, and check that the output follows: hover,
  change the series, hover again, and see the new values.
- **No test of a small gain.** A change that makes work faster by a factor, not by how it
  grows, gets its measurement in the pull request, not a test. So does a change of how the
  work grows when the old cost is a small part of what the user waits for, at the sizes that
  apps reach: a test would need a size that no app reaches to fail on the old code.

Break each test as the `test-audit` skill says: it must fail on the code before the change.
The `repeat` and `slow` jobs of CI run a changed test module 20 times on Windows, the slowest
runner: a growth test that fails there needs a larger size or a wider limit, chosen from
ratios measured under load.

## Review a change

For each loop, event handler, query or cache in the change, ask:

1. How many times does it run, and on how many items, at the sizes that apps reach?
2. Does it grow faster than the data: a search, a copy or a query inside a loop?
3. What does each call in the loop do? Follow the properties and helpers that it calls once
   per item: does one of them build a list, or get a whole collection to filter?
4. Does it run on the app's thread for longer than about 100 ms?
5. What empties each cache, and which test shows it?
6. What does it hold in memory, for each session?
7. Does one session's action loop over the other sessions, or start work for each?
8. Is a speed-up measured, on the whole operation, with the same output?
9. On the web, what would the same app in FastAPI and React do for this action, and what
   explains the gap?
