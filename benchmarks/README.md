# Benchmarks

These benchmarks measure the example apps against the [budgets](../ROADMAP.md#budgets) of the
roadmap, what a web session costs as an app grows, the web backend against other Python
frameworks, what saving idle web sessions to disk gives, what the sessions in memory cost
each request, what a click that changes many widgets costs on the web, what reads of a
shared SQLite database cost when many callbacks run at once, and what an app with long
calculations costs on the web. They are not part of the test suite.

Run a benchmark before and after work on speed, or when someone reports a slow case. No schedule
refreshes the results: each result names its commit.

## What to measure

Add a benchmark for an example app when work on its speed needs one. Measure:

- the cold start, and the first useful render;
- the latency of a filter, a sort, and a chart's update;
- the size of the responses on the web;
- the memory of each session, and of the data that the sessions share;
- the throughput with concurrent sessions;
- the cleanup once a session closes.

Use a small dataset, the million-row SQLite table of
[`uberpickups.py`](../src/examples/uberpickups.py), and an uploaded dataset within the upload
limits. Publish each result with its versions, hardware, data and settings, as the sections
below do. When you compare with another Python dashboard framework, turn its caching on, and
report the differences between the workloads rather than credit every gap to the execution
model.

The hour move's budget is measured as `uber.py` measures it, with the 200 ms debounce of the
map's job. A browser gets the map's points later, at its next poll of `/_composeui/jobs`: 50 ms
after the debounce at the soonest.

## The Uber pickups benchmark

[`uber.py`](uber.py) measures the Uber pickups example,
[`uberpickups.py`](../src/examples/uberpickups.py). It keeps the rows in SQLite, in a database
that its sessions share since [a shared database](#a-shared-database). The results below also
give a second example, `uberpickupsframe.py`, which kept the rows in a Polars frame. That example
is removed: the benchmark no longer measures it.

It reads a CSV: the 1,028,136 pickups of September 2014. The benchmark downloads it
once to `~/.cache/composeui-bench/`, so that the network is not measured.

Each case is one example on one backend:

- **`core`:** a `ModelApplication` with no renderer. It measures the app's own work.
- **`web`:** the web backend, driven over HTTP by Starlette's `TestClient`. It also measures
  the rendering of the fragments and the size of each response.

Each case does these steps, in order:

1. **Import** the example's module.
2. **Load** the rows, until the jobs are over. On the web, a first page comes before.
3. **Move the hour** to 17 (the busiest), 2 (the quietest), 11, 8 and 23. Each move samples
   up to 10,000 points for the map. Since 0.3.0, it also filters the table to the hour.
4. **Show the table**, then **sort** it by latitude. On the core, **filter** it
   (`>40.75`), then **clear the filter**. On the web, **scroll** to row 5,000.

   On the core, the benchmark moves the slider and checks the box as a renderer does. It sets
   the view's attribute, then emits its signal (`value_changed`, `toggled`).

5. **Close** the model and drop the app (core only), then check that the main view is freed.

Each run is a process of its own, so that its memory is its own. The timed runs and the
memory run are separate, because `tracemalloc` slows Python down several times.

### Run it

Install the `web` extra, then run:

```bash
uv sync --group dev --all-extras
uv run python benchmarks/uber.py --repeat 3 --output benchmarks/results/uber-<commit>.json
```

`--examples` and `--backends` select fewer cases. A timed run of a SQLite case takes about
15 s.

To measure another version, copy `uber.py` out of the repository first. Then check out the
version, such as the `v0.3.0` tag, and run the copy from the repository's root.

The JSON file holds the environment, a summary per case, and every run. For each step, the
summary gives:

- **`median_s` and `min_s`:** the time over the timed runs.
- **`kept_mib`:** the Python memory that the step keeps, measured by `tracemalloc`.
- **`peak_mib`:** the highest Python memory during the step, above its start.

## Results

Each case had 3 timed runs and 1 memory run, on two versions:

- **0.3.0:** the `v0.3.0` tag (`0fd0ef9`), in
  [`results/uber-v0.3.0.json`](results/uber-v0.3.0.json).
- **main:** `d321c3a` (0.3.1.dev27), 27 commits later, in
  [`results/uber-d321c3a.json`](results/uber-d321c3a.json).

The tables below compare these two versions. ["The hour index"](#the-hour-index) gives a later
change to the SQLite example.

The machine is an Intel Core i9-9900K (8 cores, 16 threads), with Linux in WSL2 and 15 GiB of
memory. The Python is 3.9.23. The times are medians.

### What changed in the examples

The examples do different work in the two versions:

- **The table.** In 0.3.0, the table shows all 1,028,136 rows. On main, it shows the rows of
  the hour picked, such as 73,373 rows for hour 17.
- **An hour move.** In 0.3.0, it samples the map's points. On main, it also gives the table a
  new source. The SQLite example samples the points in a job (`start_latest`), and the
  Polars example in the move's own request.
- **The filter.** The same filter (`lat` above 40.75) keeps 410,145 rows in 0.3.0, and 10,017
  rows of hour 23 on main.

Compare a step between the versions with this in mind: a sort on main sorts fewer rows, and
an hour move does more work.

### The SQLite example

| Step | Core, 0.3.0 | Core, main | Web, 0.3.0 | Web, main |
| --- | ---: | ---: | ---: | ---: |
| Import | 101 ms | 102 ms | 100 ms | 103 ms |
| First page | | | 28 ms | 55 ms |
| Load | 19.5 s | 20.3 s | 20.2 s | 21.8 s |
| Full page, loaded | | | 105 ms | 118 ms |
| Hour 17 | 569 ms | 1.59 s | 657 ms | 1.72 s |
| Hour 2 | 692 ms | 1.70 s | 751 ms | 1.79 s |
| Hour 11 | 608 ms | 1.64 s | 707 ms | 1.75 s |
| Hour 8 | 587 ms | 1.61 s | 671 ms | 1.72 s |
| Hour 23 | 610 ms | 1.66 s | 716 ms | 1.75 s |
| Show table | 0.0 ms | 0.1 ms | 11 ms | 12 ms |
| Sort | 1.83 s | 853 ms | 1.82 s | 863 ms |
| Filter | 775 ms | 411 ms | | |
| Clear filter | 1.82 s | 844 ms | | |
| Scroll | | | 13 ms | 13 ms |
| Close | 11 ms | 10 ms | | |

On the web, a step lasts until no job runs after a poll of `/_composeui/jobs`. On main, the SQLite
example's hour move therefore includes the job that samples the map's points. A browser waits
between two polls, 300 ms at most by default (`DisplayDelay`), so it gets the points later.

### The Polars example

| Step | Core, 0.3.0 | Core, main | Web, 0.3.0 | Web, main |
| --- | ---: | ---: | ---: | ---: |
| Import | 186 ms | 185 ms | 176 ms | 181 ms |
| First page | | | 6 ms | 8 ms |
| Load | 273 ms | 151 ms | 384 ms | 252 ms |
| Full page, loaded | | | 124 ms | 120 ms |
| Hour 17 | 21 ms | 31 ms | 112 ms | 137 ms |
| Hour 2 | 14 ms | 19 ms | 69 ms | 83 ms |
| Hour 11 | 21 ms | 27 ms | 117 ms | 142 ms |
| Hour 8 | 20 ms | 27 ms | 110 ms | 129 ms |
| Hour 23 | 20 ms | 26 ms | 115 ms | 132 ms |
| Show table | 0.0 ms | 0.1 ms | 11 ms | 11 ms |
| Sort | 193 ms | 11 ms | 209 ms | 26 ms |
| Filter | 83 ms | 8 ms | | |
| Clear filter | 189 ms | 10 ms | | |
| Scroll | | | 21 ms | 14 ms |
| Close | 0.0 ms | 0.0 ms | | |

### Memory

| Measure | Version | SQLite, core | SQLite, web | Polars, core | Polars, web |
| --- | --- | ---: | ---: | ---: | ---: |
| Process peak (RSS) | 0.3.0 | 101 MiB | 118 MiB | 393 MiB | 447 MiB |
| | main | 97 MiB | 112 MiB | 285 MiB | 299 MiB |
| Python peak (`tracemalloc`) | 0.3.0 | 8.3 MiB | 70.9 MiB | 22.4 MiB | 81.4 MiB |
| | main | 8.7 MiB | 25.5 MiB | 22.7 MiB | 37.1 MiB |
| Python peak of a sort | 0.3.0 | 43.4 MiB | 43.6 MiB | 43.2 MiB | 43.4 MiB |
| | main | 1.6 MiB | 1.8 MiB | 1.5 MiB | 1.8 MiB |

`tracemalloc` sees only Python's memory. It does not see SQLite's pages or the Polars frame,
which are outside Python. Use the process peak for the total.

The table keeps the ordered IDs of its rows in Python. A sort of all 1,028,136 rows (0.3.0)
peaks at about 43 MiB. A sort of one hour's rows (main) peaks below 2 MiB. On both versions
and both examples, the main view is freed when the app closes.

### Web response sizes

| Response | SQLite, 0.3.0 | SQLite, main | Polars, 0.3.0 | Polars, main |
| --- | ---: | ---: | ---: | ---: |
| First page, before the load | 14 KB | 15 KB | 10 KB | 10 KB |
| Polls until the end of the load | 239 KB | 241 KB | 239 KB | 240 KB |
| Full page, loaded | 248 KB | 249 KB | 246 KB | 247 KB |
| Hour move | 101–183 KB | 57 KB | 101–183 KB | 158–240 KB |
| Polls after an hour move | 32 B | 101–183 KB | 32 B | 32 B |
| Show table, sort, scroll | 52–54 KB | 52–55 KB | 52–54 KB | 52–55 KB |

A poll with nothing to send is 32 B.

### The hour index

This change adds an index on the hour of each row to the SQLite example, on top of `374e6f9`.
Its results are in [`results/uber-hour-index.json`](results/uber-hour-index.json), with the same
machine, Python, rows and points. The Polars example does not change, and was not measured
again.

| Step | Core, before | Core, with the index | Web, before | Web, with the index |
| --- | ---: | ---: | ---: | ---: |
| Hour 17 | 1.59 s | 308 ms | 1.72 s | 399 ms |
| Hour 2 | 1.70 s | 232 ms | 1.79 s | 289 ms |
| Hour 11 | 1.64 s | 274 ms | 1.75 s | 371 ms |
| Hour 8 | 1.61 s | 275 ms | 1.72 s | 363 ms |
| Hour 23 | 1.66 s | 269 ms | 1.75 s | 367 ms |
| Sort | 853 ms | 58 ms | 863 ms | 71 ms |
| Filter | 411 ms | 21 ms | | |
| Clear filter | 844 ms | 58 ms | | |
| Load | 20.3 s | 20.2 s | 21.8 s | 21.0 s |
| Process peak (RSS) | 97 MiB | 97 MiB | 112 MiB | 112 MiB |

- **The debounce is about 200 ms of each move.** `start_latest` waits 200 ms before it samples
  the map's points. A profile of one run on the core gives 19 to 49 ms for the points' queries,
  and 8 to 47 ms for the rest of the move.
- **A browser can get the points later.** The times above stop after a poll of
  `/_composeui/jobs`, sent as soon as the job ends. A browser waits between two polls,
  300 ms at most by default (`DisplayDelay`).
- **A study costs more.** In one separate measurement, the saved database grows from 51.6 to
  62.4 MiB, and opening a study takes 1.64 s instead of 0.35 s. `benchmarks/uber.py` does not
  measure this.

### The faster CSV import

This change makes `CSVSqliteTable` faster, on top of the hour index. Its results are in
[`results/uber-csv-import.json`](results/uber-csv-import.json), with the same machine, Python,
rows and points. The Polars example does not use this code, and was not measured again.

| Measure | Core, before | Core, after | Web, before | Web, after |
| --- | ---: | ---: | ---: | ---: |
| Load | 20.2 s | 9.67 s | 21.0 s | 9.95 s |
| Python peak of the load | 48.9 MiB | 54.3 MiB | 47.6 MiB | 53.0 MiB |
| Process peak (RSS) | 97 MiB | 102 MiB | 112 MiB | 117 MiB |

- **Most of the gain comes from repeated dates.** The file has 42,907 distinct dates in its
  1,028,136 rows. An import keeps each date parsed, and its text, until the import ends. A file
  whose dates rarely repeat gains less. This was not measured.
- **Each row keeps its checks.** The row class still converts and validates each row.
- **The web's margin is small.** Two runs can differ by about 10%, so a run can take more than
  the 10 s budget of [the roadmap](../ROADMAP.md#budgets).

### Findings

- **The hour index removed most of a SQLite hour move's time.** A move took 1.6 to 1.8 s on
  `d321c3a`, and took 0.6 to 0.75 s in 0.3.0, which did not filter the table. Each of its three
  queries scanned the 1,028,136 rows, and computed `strftime('%H', date_time)` on each row. With
  the index, a move takes 0.23 to 0.4 s.
- **A SQLite load took about 20 s on both versions, and takes about 10 s since the faster CSV
  import.** The import parses and checks each row in Python, now at about 100,000 rows per
  second. Polars reads the same file in 0.15 to 0.4 s, but its process takes about three times
  the memory.
- **A sort or a filter of a SQLite source took 0.4 to 1.8 s before the hour index.** With it,
  a sort takes 58 to 71 ms, and a filter 21 ms. The same operations on Polars took 8 to 26 ms
  on `d321c3a`. The time follows the number of rows that the table reads.
- **Main uses less memory.** The Polars process peaks at 285 MiB instead of 393 MiB. On
  the web, the process's Python memory peaks at 25 to 37 MiB instead of 71 to 81 MiB.
- **The map's points make most of the web's responses.** Up to 10,000 points give 100 to
  180 KB for each hour move. A response that changes only the table is about 55 KB.

### Limits

- **One machine, one Python.** The results come from Python 3.9 in WSL2. Other machines
  and versions give other times. Two runs of the same case can differ by about 10%, and a
  first page by more.
- **No network and no browser.** `TestClient` calls the app in the same process. A real
  browser adds the network, the page's parsing and drawing, and the poll's delay.
- **One session.** This benchmark does not measure concurrent sessions, or the memory of each
  session. See ["The web sessions benchmark"](#the-web-sessions-benchmark).
- **The web's filter is not measured.** The filter editor posts a form that the benchmark
  does not send.
- **The web's cleanup is not measured here.** This benchmark does not end a web session. See
  ["The web sessions benchmark"](#the-web-sessions-benchmark).

## The web sessions benchmark

[`sessions.py`](sessions.py) measures several web sessions of the Uber pickups example. It
has three cases. The results below also give the Polars example, `uberpickupsframe.py`, which is
removed: the benchmark no longer measures it.

- **Cleanup.** One process opens 4 sessions through Starlette's `TestClient`, one after another.
  Each session loads the rows and moves the hour once. Then all the sessions expire.
- **Left during a load.** A session expires 0.1 to 4 s after it opens. Each run is a process of
  its own, because the process can crash.
- **Concurrency.** A Uvicorn server runs in one process, and one HTTP client per session runs in
  another. All the sessions load together, then each session moves the hour without a pause.

### Run the sessions benchmark

The benchmark reads `/proc`, so it runs on Linux only.

```bash
uv run python benchmarks/sessions.py --output benchmarks/results/sessions-<commit>.json
```

The defaults run 1, 2 and 4 sessions once, and each session moves the hour 5 times. They take
about 6 minutes. `--examples`, `--sessions`, `--levels`, `--repeat`, `--rounds` and
`--left-repeat` change this. With `--levels 8`, the SQLite example takes about 20 minutes for its
load alone. The JSON file holds a summary, not each sample.

### Sessions results

The results come from `b9995b8`, on the same machine and Python as above, in
[`results/sessions-b9995b8.json`](results/sessions-b9995b8.json). They ran with
`--levels 1 2 4 --repeat 2 --rounds 3 --left-repeat 1`, with nothing else running. Since
`b9995b8`, the Polars example reads its CSV file once per process, with `shared_data`, and its
sessions share the frame. The SQLite example didn't change. The results of `3c647a3`, before
`shared_data`, are in [`results/sessions-3c647a3.json`](results/sessions-3c647a3.json): they also
have 8 sessions at once.

What each session costs, after the first session:

| Measure | SQLite | Polars | Polars at `3c647a3` |
| --- | ---: | ---: | ---: |
| Load | 9.8 s | 0.15 s | 0.22 s |
| Process memory (RSS) | 10.8 MiB | 5.1 MiB | 54 MiB |
| Temporary files | 125 MiB | none | none |
| Open file descriptors | 5 | 0 | 0 |
| Time to close | 11 ms | 0.5 ms | 0.5 ms |

The first session also takes 35 MiB (SQLite) or 233 MiB (Polars) of process memory. Each SQLite
session imports its own copy of the rows. The Polars sessions share one frame, which stays until
the process ends.

A session's end frees its main view and its model:

- **Nothing stays.** All 4 main views are freed, and no temporary file stays. The SQLite example
  returns to 8 file descriptors. The Polars example keeps the 11 that its first session opens,
  before `shared_data` too: Polars keeps the CSV file open.
- **The process memory falls little.** With 4 SQLite sessions, it falls from 126 to 107 MiB. With
  4 Polars sessions, it falls from 324 to 321 MiB: the shared frame stays.

Sessions at once, with medians:

| Sessions | SQLite load | SQLite move | SQLite moves/s | SQLite peak | Polars load | Polars move | Polars moves/s | Polars peak |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9.6 s | 0.38 s | 2.6 | 121 MiB | 0.51 s | 0.23 s | 4.5 | 306 MiB |
| 2 | 17.5 s | 0.45 s | 3.5 | 145 MiB | 0.55 s | 0.27 s | 7.3 | 317 MiB |
| 4 | 200 s | 3.5 s | 1.0 | 238 MiB | 0.66 s | 0.49 s | 8.5 | 335 MiB |

At `3c647a3`, before `shared_data`, the Polars peak was 292, 523 and 1,012 MiB for 1, 2 and 4
sessions, and 1,922 MiB for 8. The SQLite example then took 1,083 s to load with 8 sessions.

A move lasts until a poll of `/_composeui/jobs` shows that no job runs. The benchmark polls
every 50 ms during a move, and every 300 ms during a load.

A session left during a SQLite load, in 3 runs at each moment. At `b9995b8`, one run at each
moment is clean too.

| Seconds after it opens | `3c647a3` | With the fix |
| ---: | --- | --- |
| 0.1 | The job fails 3 times | Clean 3 times |
| 0.5 | The job fails 3 times | Clean 3 times |
| 1 | The process crashes 3 times | Clean 3 times |
| 2 | The job fails 3 times | Clean 3 times |
| 4 | The job fails 3 times | Clean 3 times |

- **The crash depends on timing.** In a separate check of `3c647a3` with the same moments, 5 of
  15 runs crashed, at 1 s and at 2 s. The other 10 runs ended with a failed job.
- **The fix.** With the change that `d852cea` merged, the main view is freed within 1.5 s, and no
  temporary file stays.

### Many rows per statement

This change makes `CSVSqliteTable` write many rows per statement, not one, on top of `ada2319`.
Its results are in
[`results/sessions-many-rows-per-statement.json`](results/sessions-many-rows-per-statement.json),
with the same machine, Python and options. Only the SQLite example was measured again: the Polars
example does not use this code.

| Sessions | Load, before | Load, after | Move, before | Move, after |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 9.6 s | 9.0 s | 0.38 s | 0.39 s |
| 2 | 17.5 s | 14.8 s | 0.45 s | 0.58 s |
| 4 | 200 s | 35.5 s | 3.5 s | 3.6 s |

- **Loads at once no longer wait on each row's write.** With 4 sessions, a load takes 4 times as
  long as one session's, not 21 times. The CSV's checks still run in Python, one session at a
  time.
- **Moves do not change.** A move reads rows, and each row that a query reads still hands the GIL
  over between threads.

### Ids in one text

This change makes `SqliteSource` read the ids of its rows as JSON text, and the SQLite example read
its map's points as one JSON text, on top of `2a8e74e`. Up to 100,000 ids come in one text, and
more in texts of 10,000 ids, which a temporary table numbers. Its results are in
[`results/sessions-one-text-ids.json`](results/sessions-one-text-ids.json), with the same machine,
Python and options. Only the SQLite example was measured again. The "before" columns are those
of [many rows per statement](#many-rows-per-statement).

| Sessions | Load, before | Load, after | Move, before | Move, after | Move p95, before | Move p95, after |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9.0 s | 9.3 s | 0.39 s | 0.43 s | 0.44 s | 0.45 s |
| 2 | 14.8 s | 15.4 s | 0.58 s | 0.46 s | 0.96 s | 0.59 s |
| 4 | 35.5 s | 33.3 s | 3.6 s | 0.51 s | 9.3 s | 0.80 s |

- **Moves no longer wait on each other.** With 4 sessions, a move takes 0.51 s, against 3.6 s,
  and the throughput grows from 0.9 to 7.1 moves per second. A query of the hour reads one row,
  so it hands the GIL over once.
- **Loads do not change.** Each session still imports its own copy of the CSV.
- **A large sort stays fast with several sessions.** In a separate check, 4 threads each sorted
  the whole table of 1,028,136 rows through `SqliteSource`: the slowest took 3.3 s, against
  132 s before. One thread alone took 2.8 s, against 1.9 s before: SQLite copies the ids into
  the temporary table, then Python reads them a text at a time.

### A shared database

This change reads the SQLite example's CSV file once per process, into a database that every
session shares read-only (`shared(Pickups, read_only=True)`), on top of `fde0877`. Before, each
session imported its own copy. Its results are in
[`results/sessions-shared-database.json`](results/sessions-shared-database.json), with the same
machine, Python and options. Only the SQLite example was measured again. The "before" columns
are those of [ids in one text](#ids-in-one-text).

| Sessions | Load, before | Load, after | Move, before | Move, after | Move p95, after | Peak, before | Peak, after |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9.3 s | 9.4 s | 0.43 s | 0.40 s | 0.46 s | 125 MiB | 125 MiB |
| 2 | 15.4 s | 9.3 s | 0.46 s | 0.47 s | 0.58 s | 168 MiB | 125 MiB |
| 4 | 33.3 s | 9.6 s | 0.51 s | 0.53 s | 0.73 s | 255 MiB | 129 MiB |

What each session costs, after the first session, in the cleanup case:

| Measure | Before | After |
| --- | ---: | ---: |
| Load | 9.6 s | 0.54 s |
| Process memory (RSS) | 15.2 MiB | 0.8 MiB |
| Temporary files | 125 MiB | none |
| Open file descriptors | 5 | 0 |
| Time to close | 12 ms | 0.5 ms |

- **Sessions at once load in the time of one.** The first session fills the database, and the
  others wait for that fill: with 4 sessions, a load takes 1.02 times as long as one session's,
  against 3.6 times before.
- **A later session loads in about 0.5 s.** It reads the hour's counts from the filled
  database, and imports nothing.
- **The process keeps one copy.** The first session adds 125 MiB of temporary files, and the
  next ones none. As the sessions end, the shared database stays, with its journal: 3 files and
  5 file descriptors. No other file stays, and all 4 main views are freed.
- **Moves do not change.** A move queries the database as before: with 4 sessions, 0.53 s at the
  median, just above the 500 ms budget.
- **A session left during the load is clean.** At each moment, no crash, no failed job, and no
  file left. Its main view is freed within 0.04 s.

The Polars example ran again on the same code, with the same options, in the same file. Its
results equal those of `b9995b8` within a few hundredths of a second. Side by side, with
medians:

| Sessions | SQLite load | Polars load | SQLite move | Polars move | SQLite move p95 | Polars move p95 | SQLite moves/s | Polars moves/s | SQLite peak | Polars peak |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9.4 s | 0.52 s | 0.40 s | 0.23 s | 0.46 s | 0.25 s | 2.6 | 4.5 | 125 MiB | 306 MiB |
| 2 | 9.3 s | 0.57 s | 0.47 s | 0.28 s | 0.58 s | 0.38 s | 4.3 | 7.1 | 125 MiB | 318 MiB |
| 4 | 9.6 s | 0.67 s | 0.53 s | 0.49 s | 0.73 s | 0.56 s | 7.2 | 8.5 | 129 MiB | 336 MiB |

What the sessions cost, in the cleanup case:

| Measure | SQLite | Polars |
| --- | ---: | ---: |
| The first session's load | 9.3 s | 0.26 s |
| A later session's load | 0.54 s | 0.15 s |
| The first session's process memory (RSS) | 31 MiB | 234 MiB |
| A later session's process memory | 0.8 MiB | 4.9 MiB |
| Temporary files | 125 MiB, once | none |
| Time to close | 0.5 ms | 0.6 ms |

- **Polars loads faster, SQLite keeps less in memory.** The first load reads the CSV: in 9.3 s
  into SQLite, whose CSV checks run in Python, and in 0.26 s into a Polars frame. The frame stays
  in memory: 234 MiB, against 31 MiB and a file of 125 MiB for SQLite.
- **Both share their data.** A later session adds 0.8 MiB with SQLite, and 4.9 MiB with Polars.
- **Polars moves faster.** With 4 sessions, a Polars move takes 0.49 s at the median, within the
  500 ms budget, and a SQLite move 0.53 s. At the 95th percentile, both are above it: 0.56 s and
  0.73 s.

### Sessions findings

- **The SQLite example does not scale past 2 sessions at once.** From 2 to 4 sessions, a load
  takes about 11 times as long, and a move about 8 times as long. Moves also become slower after
  the loads are over. With [many rows per statement](#many-rows-per-statement), a load takes 2.4
  times as long, and a move 6 times. With [ids in one text](#ids-in-one-text), a move takes
  1.1 times as long, but a load still 2.2 times. With [a shared database](#a-shared-database),
  a load takes as long with 4 sessions as with one.
  ["Why SQLite sessions slow down"](#why-sqlite-sessions-slow-down) gives the cause.
- **The budget holds for one SQLite session.** A move takes 0.38 s, within the 500 ms budget of
  [the roadmap](../ROADMAP.md#budgets). With 2 sessions, the median is 0.45 s, but the 95th
  percentile is 0.94 s. With [ids in one text](#ids-in-one-text), 4 SQLite sessions take 0.51 s
  at the median, just above the budget, and 0.53 s with [a shared database](#a-shared-database).
  Polars stays within the budget up to 4 sessions at the median, and its 95th percentile at 4
  sessions is 0.55 s.
- **Shared data takes Polars' memory down to the size of the frame.** 4 sessions peak at 335 MiB,
  against 1,012 MiB before `shared_data`: each session after the first adds 5 MiB, not 54 MiB.
  Loads and moves take the same time. Throughput stops growing at about 9 moves per second, from
  4 sessions.
- **A shared database takes the SQLite example's disk down to one copy.** Before, at 125 MiB
  per session, the 1,000 sessions of `max_sessions` would take about 125 GB. With
  [a shared database](#a-shared-database), the process keeps one copy of 125 MiB.

### Why SQLite sessions slow down

The cause is the hand-over of Python's global interpreter lock (GIL) between CPUs, for nearly each
row. As the measures below suggest, each row that SQLite reads or writes gives the GIL to another
thread. On several CPUs, the system must wake that thread on another CPU, which is slow.

These checks ran apart, with one `UberPickupsModel` per worker and no web code. A load reads the
first 300,000 rows. A query run calls `pickup_points` 10 times. The times are of the slowest
worker, in one run.

| 4 workers | Load | Query run |
| --- | ---: | ---: |
| One worker alone | 2.9 s | 0.18 s |
| 4 threads, all CPUs | 58 s | 22 s |
| 4 threads, 4 CPUs | 59 s | 22 s |
| 4 threads, 2 CPUs | 9.8 s | 3.6 s |
| 4 threads, 1 CPU | 10.4 s | 0.75 s |
| 4 processes, all CPUs | 3.0 s | 0.19 s |

- **The time goes to the system.** A load of 4 threads on all CPUs takes 70 s of system time and
  4.6 million voluntary context switches. On one CPU, it takes 0.3 s and 5,891.
- **The switch interval does not matter.** `sys.setswitchinterval` from 0.05 ms to 50 ms gives
  55 to 61 s for the load.
- **The disk does not matter.** A database in `/dev/shm` gives 56.5 s for the load.
- **Python 3.14 behaves the same.** 4 threads on all CPUs give 61 s for the load and 20 s for the
  query run. One worker alone takes 1.8 s and 0.11 s.
- **A statement of many rows gives the GIL away once.** In a separate check with `sqlite3` alone,
  each thread inserts 300,000 generated rows into a database of its own. One statement per row
  takes 0.52 s for one thread, and 66 s for 4 at once. Statements of 249 rows take 0.23 s and
  1.0 s. `CSVSqliteTable` now writes such statements
  ([many rows per statement](#many-rows-per-statement)).
- **`fill_from_frame` checks the columns in Polars.** In another check, each thread imports a
  generated Polars frame of 300,000 rows into an `UberPickupsModel`. It takes 1.0 s for one
  thread, and 3.2 s for 4 at once. Before, `fill_from_frame` checked each row in Python, and took
  3.2 s and 57 s. For 1,000,000 rows, the import's Python peak is 51 MiB, against 53 MiB before.

With the Uvicorn server alone on one CPU, in one run of the concurrency case:

| Sessions | Load, all CPUs | Load, one CPU | Move, all CPUs | Move, one CPU |
| ---: | ---: | ---: | ---: | ---: |
| 4 | 206 s | 36 s | 3.9 s | 0.67 s |
| 8 | 1,083 s | 74 s | 38 s | 1.3 s |

The move on one CPU is still above the 500 ms budget. The scripts of these checks are not in the
repository. A machine without a virtual machine's layer can pay less for each hand-over: all of
these results come from WSL2. Keeping a server on one CPU was not measured with Polars, whose own
threads it would limit.

### Sessions limits

- **No pause between moves.** Each client moves the hour as soon as the last move ends, which is
  more than a real user does. Real sessions with pauses can do better. This was not measured.
- **Forced expiry.** The benchmark sets the store's private `_ttl` to 0 to end the sessions. In
  use, an open page's polls keep its session alive.
- **One machine, one Python.** The results come from Python 3.9 in WSL2, with few runs.
- **One server process.** The benchmark does not measure several processes.
- **No browser.** The clients send requests only. They do not parse or draw the pages.

## The session size benchmark

[`sizes.py`](sizes.py) measures what a web session costs as an app grows. Its apps are built
from one row: a label, a text input, an int input, a checkbox and a button. They grow in two
ways:

- **Sections.** One page of 2 to 65 sections of 10 rows, all shown.
- **Pages.** A router of 1 to 20 pages of 10 rows, one shown.

For each app, Starlette's test client opens 20 sessions in the benchmark's own process. The
memory of a session is what Python allocates for it, measured by `tracemalloc`. The benchmark
also times 30 first pages, and weighs one.

### Run the size benchmark

```bash
uv run python benchmarks/sizes.py --output benchmarks/results/sizes-<commit>.json
```

`--sections` and `--pages` choose the sizes. It takes about a minute. To measure another
version, set `PYTHONPATH` to that version's `src` folder: the results then name the folder that
ComposeUI was imported from (`imported_from`), and the checkout's commit.

### Size results

The results come from Python 3.9.23 on the same machine as above, for two versions:

- **`399c2d5`:** before the work on the sessions' memory, in
  [`results/sizes-399c2d5.json`](results/sizes-399c2d5.json).
- **`c29c765`:** with the shared signals and handler tables (#236) and the pages and tabs built
  once shown (#237), in [`results/sizes-c29c765.json`](results/sizes-c29c765.json).

| App | Views | Memory, `399c2d5` | Memory, `c29c765` | First page, `399c2d5` | First page, `c29c765` |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 sections | 133 | 268 KiB | 123 KiB | 15 ms | 15 ms |
| 10 sections | 621 | 1,185 KiB | 497 KiB | 53 ms | 54 ms |
| 40 sections | 2,451 | 4,632 KiB | 1,903 KiB | 197 ms | 204 ms |
| 65 sections | 3,976 | 7,532 KiB | 3,102 KiB | 316 ms | 329 ms |
| 1 page | 74 | 161 KiB | 83 KiB | 13 ms | 14 ms |
| 5 pages | 322 | 627 KiB | 187 KiB | 24 ms | 21 ms |
| 10 pages | 632 | 1,209 KiB | 320 KiB | 37 ms | 30 ms |
| 20 pages | 1,252 | 2,372 KiB | 579 KiB | 65 ms | 49 ms |

### Size findings

- **A session's memory grows with its views.** A view costs about 1.9 KiB in `399c2d5`, and
  0.8 KiB in `c29c765`.
- **Pages not shown cost less.** With 20 pages, a session takes 76% less memory, and its first
  page 25% less time, as only the shown page is built.
- **A page that shows every view takes as long as before.** Its time goes to building the views
  and their HTML: 1.1 MiB of HTML for 65 sections.

## The many changes benchmark

[`many_changes.py`](many_changes.py) measures a click that changes many widgets on the web. Each
of its apps has one button, and each click changes N widgets:

- **Labels.** N labels, each given a new text.
- **Form.** N / 5 rows of the session size benchmark's row. Each click gives the label, the text
  input, the int input and the checkbox of each row a new value, so it changes 4 widgets of 5.

Starlette's test client sends the clicks to one warm session, in the benchmark's own process.
The time of a click is the whole request: the event, the callback, and the fragments rendered.
The benchmark gives the median of 15 rounds of 20 clicks, in wall time and in CPU time.

### Run the many changes benchmark

```bash
uv run python benchmarks/many_changes.py --output benchmarks/results/many-changes-<commit>.json
```

`--widgets` chooses the values of N (100 and 400 by default). It takes about 20 s.

### Many changes results

The results come from Python 3.9.23 on the same machine as above, for two versions:

- **`8d168094`:** before the change, in
  [`results/many-changes-8d168094.json`](results/many-changes-8d168094.json).
- **Plain root tag:** with the root tag of a widget shown without a tooltip or an Enlarge button
  written in one step, in
  [`results/many-changes-plain-root.json`](results/many-changes-plain-root.json).

| App | Fragments | CPU, `8d168094` | CPU, plain root tag | Saved |
| --- | ---: | ---: | ---: | ---: |
| 100 labels | 100 | 5.25 ms | 4.42 ms | 16% |
| 400 labels | 400 | 14.99 ms | 12.68 ms | 15% |
| Form, 100 widgets | 80 | 5.26 ms | 4.85 ms | 8% |
| Form, 400 widgets | 320 | 16.16 ms | 14.34 ms | 11% |

The two versions ran in turn, twice. The second runs gave the same savings within 2 points.

## The frameworks benchmark

[`frameworks.py`](frameworks.py) compares the web backend with Streamlit, Panel, Dash and NiceGUI
on one app of 20 pages of 10 rows. Each row has a label, a text input, an int input, a checkbox and
an Apply button, which writes "Applied" and the row's number in the label. Each framework has its
twin of the app in [`twins/`](twins), written as that framework's users write apps:

- **ComposeUI:** a `Router` of `PageView`s.
- **Streamlit:** `st.navigation`, its pages built by the script.
- **Panel:** `pn.Tabs` with `dynamic=True`, which draws only the shown tab.
- **Dash:** links, and a callback that builds the page. Gunicorn serves it, with one worker and
  8 threads.
- **NiceGUI:** links, and `ui.sub_pages`, which builds the page shown.

Each framework runs its own server, in a virtual environment of its own, on the same Python. The
benchmark makes the environments with `uv`, at the versions that `PINS` names, and keeps them
in `~/.cache/composeui-bench/frameworks/`. Headless Chromium drives each app through
Playwright, as a user does. The benchmark reads the server's memory and CPU time from Linux's
`/proc`, for the whole process tree. For each framework, a new server for each run:

- **Start:** from the server's launch to its first answer.
- **First page:** a new browser context, until the page's ten Apply buttons show. The median of
  10.
- **Bytes:** what a new browser context receives for its first page, HTTP and WebSocket.
- **Click:** an Apply, until its label says so. The median of 10.
- **Page switch:** a link, or a tab on Panel, until the page's buttons show. The median of 10.
- **Bytes per interaction:** what the page sends and receives for a click, a page switch, and a
  text typed into a row's input, then Tab. The bodies of the HTTP requests and responses, as on
  the wire, and the WebSocket frames, without headers. The median of 6, each measured from 1 s
  of quiet before it to 1 s after.
- **Per session:** the memory and the CPU time of 50 sessions kept open, per session.
- **Explored:** the memory of 10 sessions that opened each page, per session. They open after the
  50 sessions closed, and the server reuses the memory of these. Compare two commits of ComposeUI
  with it, not two frameworks.

Two other measures show what the pages that a session left cost, each on a new server:

- **Visited:** the memory of 20 sessions once each has opened 1, 3, 5, 10, then 20 pages, per
  session. The sessions all stay open, so no memory is reused.
- **Return:** a session fills the first row of 6 pages, then shows the 6 pages in turn, 20 times.
  Each page shows again after the 5 others. The benchmark takes the time in the page, from the click
  until the page's buttons show, without Playwright's own waits. It also takes the server's CPU
  time, and checks whether the text, the check box and the applied label are as the user left
  them.

### Run the frameworks benchmark

It needs Linux, `uv`, and Playwright's Chromium:

```bash
uv run --group browser playwright install chromium
uv run --group browser python benchmarks/frameworks.py \
    --output benchmarks/results/frameworks-<commit>.json
```

The defaults run each framework 3 times, on Python 3.12, in about half an hour. They leave out the
two measures of the pages left: `--measures memory return` takes these instead, in about the same
time. `--repeat` changes the number of runs. `--frameworks` chooses the other frameworks,
`--python` the servers' Python, and `--commits` adds older commits of ComposeUI, which
`git archive` extracts. Their dependencies are the checkout's.

### Frameworks results

The results come from `6df8983b`, with each server on Python 3.12, Chromium 148, on the same
machine as above, in [`results/frameworks-6df8983b.json`](results/frameworks-6df8983b.json). They
are medians of 5 runs. The runs came before the merge: the files call this code `a0a152d4`, its
commit on the pull request's branch, whose `src` is the same. In the files, `ComposeUI` alone is
the benchmark's checkout, `a4a67835`, an older commit.

| Measure | ComposeUI | Streamlit 1.68.0 | Panel 1.11.2 | Dash 4.5.2 | NiceGUI 4.2.0 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Start | 0.6 s | 0.9 s | 1.7 s | 0.5 s | 1.2 s |
| Idle server | 60 MiB | 65 MiB | 162 MiB | 86 MiB | 91 MiB |
| First page | 137 ms | 1,084 ms | 960 ms | 186 ms | 274 ms |
| Bytes, first page | 125 KiB | 2,783 KiB | 916 KiB | 1,121 KiB | 436 KiB |
| Click | 68 ms | 146 ms | 68 ms | 68 ms | 67 ms |
| Page switch | 67 ms | 175 ms | 215 ms | 67 ms | 74 ms |
| Memory per session | 453 KiB | 115 KiB | 14,113 KiB | 14 KiB | 453 KiB |
| CPU time per session | 47 ms | 283 ms | 592 ms | 23 ms | 145 ms |

The bytes of each interaction, sent and received:

| Interaction | ComposeUI | Streamlit | Panel | Dash | NiceGUI |
| --- | ---: | ---: | ---: | ---: | ---: |
| Click, sent | 11 B | 1,794 B | 240 B | 332 B | 199 B |
| Click, received | 120 B | 15,863 B | 261 B | 88 B | 61 B |
| Page switch, sent | 15 B | 107 B | 1,521 B | 213 B | 107 B |
| Page switch, received | 1,430 B | 15,859 B | 17,458 B | 6,024 B | 9,810 B |
| Text typed, sent | 45 B | 1,741 B | 254 B | 0 B | 123 B |
| Text typed, received | 176 B | 15,859 B | 128 B | 0 B | 0 B |

The pages left, in
[`results/frameworks-pages-6df8983b.json`](results/frameworks-pages-6df8983b.json). `734ae838` is
the commit before `WebSettings.kept_pages`, which keeps the widgets of every page shown:

| Measure | ComposeUI | ComposeUI `734ae838` | Streamlit | Panel | Dash | NiceGUI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory per session, 1 page opened | 474 KiB | 469 KiB | 170 KiB | 19,223 KiB | 116 KiB | 468 KiB |
| 3 pages | 496 KiB | 484 KiB | 189 KiB | 20,494 KiB | 117 KiB | 491 KiB |
| 5 pages | 502 KiB | 525 KiB | 244 KiB | 21,710 KiB | 117 KiB | 498 KiB |
| 10 pages | 503 KiB | 614 KiB | 380 KiB | 24,907 KiB | 117 KiB | 550 KiB |
| 20 pages | 509 KiB | 805 KiB | 653 KiB | 31,187 KiB | 117 KiB | 571 KiB |
| Return to a page, in the browser | 17 ms | 14 ms | 101 ms | 85 ms | 13 ms | 19 ms |
| Return to a page, server's CPU time | 4.4 ms | 2.8 ms | 38 ms | 34 ms | 2.2 ms | 4.8 ms |
| The page holds what the user gave | yes | yes | no | yes | no | no |

The memory per session differs by 4% at most between the runs for ComposeUI and Panel, and by up to
16% for the others.

The earlier runs are in [`results/frameworks-4bbf7d7.json`](results/frameworks-4bbf7d7.json),
[`results/frameworks-b5a68c9.json`](results/frameworks-b5a68c9.json), which names the commit of
the benchmark's branch, `d93c2c3`, and
[`results/frameworks-c29c765.json`](results/frameworks-c29c765.json). They used older versions of
the frameworks, without NiceGUI. On `4bbf7d7`, a session of ComposeUI took 401 KiB and 63 ms of CPU
time, and its first page 64 KiB and 139 ms.

The runs on `b5a68c9` and `c29c765` counted fewer bytes for a first page. Their counter waited with
`time.sleep`, during which Playwright doesn't give the page's events, and missed the requests that
ended then. For Dash, they measured 310 to 520 KiB.

### Frameworks findings

- **ComposeUI's first page is the fastest and the lightest.** It sends 125 KiB, of which 38 KiB are
  its font, against 436 KiB for NiceGUI, and 0.9 to 2.7 MiB for Panel, Dash and Streamlit.
- **A click takes the floor's time,** on every framework but Streamlit, which takes about twice as
  long, as it runs its script again. A page switch takes the floor's time on ComposeUI and Dash, a
  little more on NiceGUI, and about 3 times as long on Streamlit and Panel.
- **ComposeUI's page switches are the lightest.** One receives 1.4 KiB, against 5.9 KiB for Dash,
  9.6 KiB for NiceGUI, and 15 to 17 KiB for Streamlit and Panel. A click sends 11 B and receives
  120 B. NiceGUI and Dash receive less, 61 B and 88 B, and send more, 199 B and 332 B.
- **ComposeUI sends each change of an input,** 45 B, because its server keeps the field's value.
  Dash sends a value only to a callback that reads it, and this app has none for the input.
  Streamlit runs its script again, and receives 15.5 KiB.
- **The pages that a user explores add almost nothing to a session of ComposeUI.** It keeps the
  widgets of the last 3 pages shown. From 3 to 20 pages, its memory grows by 13 KiB, against
  321 KiB before. The return to a page takes 2.5 ms more, of which 1.7 ms of the server's CPU time.
- **A session of ComposeUI starts larger than Streamlit's, and ends smaller.** It takes 2.8 times
  Streamlit's memory on the first page, and 22% less once the 20 pages were opened. It takes as
  much as NiceGUI's on the first page, and about 60 times less than Panel's at 20 pages.
- **Only ComposeUI and Panel hold what the user gave to a page left.** The twins of Streamlit, Dash
  and NiceGUI build the page anew, with empty fields. An app can keep the values itself there, with
  more code, and their memory where it keeps them.
- **With `session_idle`, an idle session of ComposeUI leaves the memory.** It took about 83 KiB
  on disk instead, when measured (see [the long-running benchmark](#the-long-running-benchmark)).
- **Dash keeps almost nothing per session.** Its server holds no state for a session, so it
  cannot keep a session's jobs or data either.

### Frameworks limits

- **An app without data.** The app holds widgets only. With data, how each framework loads and
  keeps it decides most of the memory. Measure a data app the same way before you compare the
  frameworks in general.
- **The frameworks as written, not tuned.** No caching, and each framework's default server.
- **Different models.** Dash keeps no state on the server: a browser sends what each callback
  needs. Streamlit runs the script again on each event, and drops the values of the widgets of a
  page left. NiceGUI keeps the widgets of the page shown. ComposeUI and Panel keep each session's
  views.
- **Streamlit's return can take longer than the time measured.** Its page can still show buttons of
  the page left when the new content appears, and the time stops then.
- **An empty cache.** Each first page comes to a new browser context, which loads the
  framework's scripts. A returning user's browser has them.
- **A floor.** A click and a page switch take at least about 66 ms in this setup, whatever the
  framework: Playwright and the browser take most of it.
- **Bytes without headers.** An interaction of ComposeUI or Dash is an HTTP request, whose
  headers the table leaves out: about 1.5 KiB for a ComposeUI click, with the session cookie.
  Streamlit, Panel and NiceGUI send theirs over a WebSocket, whose frames have almost no headers.
- **One machine.** The results come from one machine, in WSL2.

## The idle sessions benchmark

[`idle_sessions.py`](idle_sessions.py) measures what `session_idle` gives: the memory that saving
idle sessions to disk frees, and the time to save and wake them. It serves the frameworks
benchmark's app with Uvicorn, in a process of its own, and drives it with headless Chromium.
Each case opens two batches of sessions, one after the other, on a new server:

- **Kept:** the first batch stays in memory while the second opens.
- **Hibernated:** one sweep saves the first batch to disk before the second opens. The case
  checks that each session and its main view are freed.

Python rarely gives the memory that it frees back to the system. Its small objects live in
arenas, and an arena goes back only once all of its objects are freed. So the server's RSS
doesn't drop after a sweep, and the drop can't measure the freed memory. The second batch shows
it instead: it reuses it. The benchmark compares the RSS of the two cases once both batches are
open, and also reads Python's allocated blocks.

Each user types in an input. After the second batch, the hibernated case reloads the page of
each session of the first batch, which wakes it. It checks the input's value, the address, and
the session cookie.

### Run the idle sessions benchmark

It needs Linux, `uv`, and Playwright's Chromium:

```bash
uv run --group browser python benchmarks/idle_sessions.py \
    --output benchmarks/results/idle-sessions-<commit>.json
```

The defaults run batches of 50 sessions on the first page, and batches of 10 sessions that open
every page, 3 times each, in about 6 minutes. `--sessions`, `--explorers` and `--repeat` change
this.

### Idle sessions results

The results come from `4bbf7d7`, with the server on Python 3.12, Chromium 148, on the same
machine as above, in [`results/idle-sessions-4bbf7d7.json`](results/idle-sessions-4bbf7d7.json).
The memory is the median of 3 runs, which differ by 0.1 MiB at most.

| Measure | 50 sessions, first page | 10 sessions, every page |
| --- | ---: | ---: |
| First batch | 22.9 MiB | 10.5 MiB |
| Second batch, first one kept | 18.3 MiB | 7.3 MiB |
| Second batch, first one saved | 0.1 MiB | 0.2 MiB |
| Both batches, first one kept | 41.2 MiB | 17.9 MiB |
| Both batches, first one saved | 29.6 MiB | 15.8 MiB |
| Memory saved | 11.5 MiB | 2.0 MiB |
| On disk per session | 83 KiB | 83 KiB |
| Save per session | 18 ms | 34 ms |
| Wake, page reload (median) | 140 ms | 138 ms |

### Idle sessions findings

- **The second batch reuses the memory of the first.** It takes almost nothing once the first
  batch is on disk.
- **The first sweep costs about 5 to 7 MiB, once per process.** Saving makes `cattrs` generate
  its functions for each view class, and they stay. This cost takes most of the saving with 10
  sessions. Later sweeps don't pay it.
- **A session on disk takes 83 KiB,** whether it opened one page or all of them: its study holds
  the views of every page.
- **A woken page loads as fast as a first page,** 140 ms against 141 ms in the frameworks
  benchmark.

### Idle sessions limits

- **A sweep on demand.** The benchmark sets `session_idle` to 0 for one sweep, once the requests
  have ended. The server's own timer, and sessions that come and go during a sweep, are in the
  long-running benchmark below.
- **The reload only.** A session also wakes on an action from a page that was not reloaded. The
  server then answers with `HX-Refresh`, which the benchmark doesn't measure.
- **An app without data.** A model's data adds to what a session saves and frees.

## The long-running benchmark

[`hibernation_soak.py`](hibernation_soak.py) runs a server as in a deployment, with and without
`session_idle`, and reads its memory over time. Uvicorn serves the frameworks benchmark's app in a
process of its own. Users arrive at a steady rate. Each user:

1. opens the app and types in an input;
2. opens 3 pages by their tabs and clicks Apply;
3. leaves the tab idle.

One user in 4 comes back 120 s after arriving. It reloads its page, checks the page and its
input's value, and types again. In the hibernated mode, this reload wakes the session from disk.
Apply's label isn't checked: a label is UI text, which a study doesn't keep.

The clients send HTTP requests as htmx does, without a browser. The server's own timer saves the
idle sessions. `session_ttl` is 24 hours, so no session ends. Every second, the benchmark reads the
server's RSS and the size of its saved sessions, until 90 s after the last request.

### Run the long-running benchmark

It reads `/proc`, so it runs on Linux only. It needs `uv`:

```bash
uv run python benchmarks/hibernation_soak.py \
    --output benchmarks/results/hibernation-soak-<commit>.json
```

The defaults run 600 users, 2 per second, with `session_idle` at 30 s in the hibernated mode.
Each mode runs once, in about 17 minutes for both. `--users`, `--rate`, `--pages`, `--idle`,
`--come-back`, `--back-after` and `--settle` change this.

### Long-running results

The results come from `4bbf7d7`, with the server on Python 3.12, on the same machine as above,
in [`results/hibernation-soak-4bbf7d7.json`](results/hibernation-soak-4bbf7d7.json). Each mode
ran once.

| Measure | Kept in memory | `session_idle = 30` |
| --- | ---: | ---: |
| Server RSS at the start | 46 MiB | 46 MiB |
| Server RSS after 600 users | 301 MiB | 112 MiB |
| On disk after 600 users | 0 MiB | 49 MiB |
| First page, median and p95 | 39 ms, 70 ms | 38 ms, 137 ms |
| Action, median and p95 | 4.8 ms, 5.7 ms | 4.9 ms, 13.2 ms |
| Action, slowest | 17 ms | 84 ms |
| Returning user's reload, median and p95 | 34 ms, 39 ms | 126 ms, 209 ms |

Without `session_idle`, the server's RSS grows by 0.42 MiB for each user, until the last one
arrives. With it, the RSS grows quickly for the first minute, then slowly, and stops at 112 MiB.
At 2 users per second, the sessions of the last 30 to 45 s are in memory, about 60 to 90 of them.
The server keeps the memory that this many live sessions took at their peak, and reuses it.

### Long-running findings

- **The memory follows the active users, not all the users.** With `session_idle`, 600 users
  took 66 MiB above the idle server, against 255 MiB without it. More users who leave their tabs
  idle add disk, not memory.
- **A session on disk takes about 83 KiB,** as in the idle sessions benchmark.
- **The sweeps slow some requests down.** A sweep saves sessions in a thread, which shares
  Python's interpreter with the requests. The median doesn't change, but the p95 of an action
  goes from 5.7 to 13 ms, and the slowest action takes 84 ms.
- **A returning user waits for the wake.** Its reload takes 126 ms instead of 34 ms, without the
  browser's time.

### Long-running limits

- **One run of each mode.** The RSS curves are smooth, but the p95 and the slowest times can
  change from run to run.
- **Without a browser.** The times leave out the browser's work, and the page's scripts. A
  returning user's browser also takes its time to draw the page.
- **An app without data.** A model's data adds to what a session saves, frees and wakes.
- **One rate.** The memory with `session_idle` depends on the users active at once. Their number
  is the arrival rate times the sum of `session_idle` and the sweep's interval.

## The resident sessions benchmark

[`resident_sessions.py`](resident_sessions.py) measures what the sessions in memory cost each
request, when only a few of them are active. A Uvicorn server serves a main view of one text
input, in a process of its own. The client:

1. opens the sessions one after another, with no browser;
2. sends input events from 32 or 128 of them at once, for 10 s, each one as soon as its
   previous answer comes.

The client sends from 4 processes, each with a share of the active sessions, which start
together. One process alone takes a whole CPU at about 700 events per second, and then sets
the pace itself. Each process records the share of a CPU that it took: near 100%, the client
and not the server sets the pace. The other sessions stay idle. `session_ttl` is 1 hour, so no
session ends during a run.

### Run the resident sessions benchmark

It needs `uv`:

```bash
uv run --extra web python benchmarks/resident_sessions.py \
    --output benchmarks/results/resident-sessions-<commit>.json
```

The defaults run the sessions of the clients alone, then 1,000 and 3,000 sessions, each with 32
and 128 clients, 3 times on a new server each, in about 6 minutes. `--sessions`, `--clients`,
`--seconds`, `--repeat` and `--client-processes` change this.

### Resident sessions results

The results come from Python 3.9.25 on the same machine as above, for two versions:

- `46e74f6`, where each request checks the expiry of every session, in
  [`results/resident-sessions-46e74f6.json`](results/resident-sessions-46e74f6.json);
- `46e74f6` with this change, where a request checks its own session, and every session at
  most once a second, in
  [`results/resident-sessions-expiry-checks.json`](results/resident-sessions-expiry-checks.json).

Each value is the median of 3 runs. The busiest client process took at most 42% of a CPU.

| Sessions in memory | Clients | Events/s, each session | Events/s, once a second | Median, each session | Median, once a second |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 32 | 32 | 996 | 1,085 | 31 ms | 29 ms |
| 1,000 | 32 | 525 | 1,047 | 59 ms | 29 ms |
| 3,000 | 32 | 267 | 1,059 | 119 ms | 29 ms |
| 128 | 128 | 918 | 1,031 | 137 ms | 122 ms |
| 1,000 | 128 | 516 | 969 | 244 ms | 123 ms |
| 3,000 | 128 | 270 | 929 | 461 ms | 124 ms |

### Resident sessions findings

- **The idle sessions cost each request little now.** When each request checked every session,
  3,000 sessions took nearly 3/4 of the events per second. Now, with 32 clients, 3,000 sessions
  give 1,059 events per second, against 1,085 with 32 sessions.
- **The check of every session was the cost.** It ran under the store's lock, so the requests
  waited for each other's checks.
- **Some cost remains with many clients, in Python 3.9's garbage collector.** With 128 clients,
  3,000 sessions give 929 events per second, against 1,031 with 128 sessions, and their 95th
  percentile goes from 151 ms to 254 ms. A separate run timed each collection. Python 3.9 walks
  every object in memory once enough objects have lived through its quick collections, even
  objects still in use, such as those of the requests in flight. With 3,000 sessions, a walk
  goes through about 740,000 objects and takes up to 0.2 s. With 128 clients, 8 walks in 11 s
  took 13–15% of the server's time, and found almost no garbage.
- **Python 3.14 removes most of that cost.** Its collector works in small steps. In the same
  run on Python 3.14.2, the collections took about 2% of the server's time, with pauses of at
  most about 70 ms.
- **More clients at once get a few fewer events per second:** 1,031 with 128 clients, against
  1,085 with 32.

### Resident sessions limits

- **One machine, one Python.** The results come from Python 3.9 in WSL2, with 3 runs. The
  client and the server share the machine.
- **The collector's times are apart.** They come from 2 runs of each case, with a server that
  timed each collection, and are not in the result files.
- **An app of one input.** A larger page takes longer to render each answer, so the cost of the
  checks is a smaller share of each request.
- **Without a browser.** The times leave out the browser's work.

## The concurrent reads benchmark

[`concurrent_reads.py`](concurrent_reads.py) measures the web backend when many callbacks read
a shared SQLite database at once ([issue #502](https://github.com/ehmoussi/composeui/issues/502)).
A Uvicorn server serves an app in a process of its own. Its `shared` database has a million
items in 100 projects, with an index on `(project, id DESC)`, and a table of reviews. Each
session shows a page of 25 items of its project in a `TableView`. Its buttons do these actions:

- **Turn the page:** read the next 25 items, 6 columns, ordered by `id`.
- **Change the project:** count the project's items and failures, and average their values,
  then read its first page.
- **Add a review:** write a review of the first item shown, by the session's browser.
- **Ask a service:** wait 50 ms, as a call to another server would (`time.sleep`).

The client opens 50 sessions, each with a browser of its own, and warms each one with a page
turn. Then each session sends 30 actions, each as soon as its previous answer comes, from 4
processes. Each session starts at its own place in a sequence of 10 actions. Each workload has
its own sequence:

| Workload | Page turns | Project changes | Reviews | Service calls |
| --- | ---: | ---: | ---: | ---: |
| `mixed` | 6 | 2 | 2 | 0 |
| `read` | 8 | 2 | 0 | 0 |
| `write` | 2 | 1 | 7 | 0 |
| `slow_io` | 5 | 1 | 1 | 3 |

The server runs every callback in AnyIO's default pool of threads (`run_in_threadpool`). The
benchmark sets the pool's size: 1, 4, 8 or 40 threads, 40 being AnyIO's default. The callbacks
read in one of two ways:

- **`connection()`**, as `SqliteTable.fetch` does: the queries of every session take turns.
- **`reading()`**, as the windows of a `SqliteSource` do: each thread reads on a connection of
  its own, during the other threads' queries.

The server times each callback, and in each query, the wait for its connection, the
`execute`, and the `fetchall`. It also gives its own CPU time over the run. After each run, the
benchmark checks that every review is in the database once, by its author, on an item of its
project, and that each session's label shows its own reviews only.

### Run the concurrent reads benchmark

It needs `uv`:

```bash
uv run --extra web python benchmarks/concurrent_reads.py \
    --output benchmarks/results/concurrent-reads-<commit>.json
```

The first run writes the database to `~/.cache/composeui-bench/concurrent-reads.sqlite`, and
the next runs use it again. The defaults run each workload with 1, 4, 8 and 40 threads,
twice, in about 10 minutes: in the order 1, 4, 8, 40, then 40, 8, 4, 1. `--reads reading` reads
on a connection of each thread. `--page-query json` reads each page as one JSON text, in one
step of SQLite. `--switch-interval` sets the server's `sys.setswitchinterval`. `--tokens`,
`--workloads`, `--sessions`, `--actions`, `--repeat` and `--client-processes` change the rest.

To run it on a free-threaded Python, give it an environment of its own, so that `uv` leaves the
project's `.venv` alone:

```bash
UV_PROJECT_ENVIRONMENT=.venv-314t uv run --python 3.14t --extra web --no-dev --with httpx2 \
    python benchmarks/concurrent_reads.py --reads reading
```

A free-threaded Python turns the GIL back on to import a module that needs it. The results
give the server's state in `server_gil_enabled`.

### Concurrent reads results

The results come from `dd76f952` on Linux in WSL2, with 16 CPUs. Each value is the mean of 2
runs:

- [`results/concurrent-reads-connection.json`](results/concurrent-reads-connection.json):
  Python 3.9, `connection()`;
- [`results/concurrent-reads-reading.json`](results/concurrent-reads-reading.json): Python
  3.9, `reading()`;
- [`results/concurrent-reads-reading-json.json`](results/concurrent-reads-reading-json.json):
  Python 3.9, `reading()`, a page in one JSON text;
- [`results/concurrent-reads-switch-0.5ms.json`](results/concurrent-reads-switch-0.5ms.json)
  and [`results/concurrent-reads-switch-20ms.json`](results/concurrent-reads-switch-20ms.json):
  Python 3.9, `reading()`, switch intervals of 0.5 ms and 20 ms;
- [`results/concurrent-reads-py313.json`](results/concurrent-reads-py313.json) and
  [`results/concurrent-reads-py313-json.json`](results/concurrent-reads-py313-json.json):
  Python 3.13, `reading()`, rows and JSON;
- [`results/concurrent-reads-py314t.json`](results/concurrent-reads-py314t.json): Python
  3.14.9 free-threaded, `reading()`, with the GIL off in every run.

Every run passed its checks.

The `mixed` workload on Python 3.9, by the size of the pool. "Fetch" is the median time of a
query's `fetchall`, and "Wait" the median wait for a connection:

| Threads | Requests/s, `connection()` | Requests/s, `reading()` | CPU ms/request, `connection()` | CPU ms/request, `reading()` | p95, `connection()` | p95, `reading()` | Wait, `connection()` | Fetch, `reading()` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 131 | 139 | 7.7 | 7.4 | 567 ms | 409 ms | 0.03 ms | 0.08 ms |
| 4 | 139 | 219 | 7.8 | 8.8 | 405 ms | 268 ms | 11.9 ms | 4.1 ms |
| 8 | 141 | 112 | 7.7 | 15.7 | 406 ms | 492 ms | 37.7 ms | 68 ms |
| 40 | 144 | 112 | 7.5 | 16.2 | 571 ms | 576 ms | 229 ms | 332 ms |

The `mixed` workload with `reading()` and 40 threads, in each case:

| Case | Requests/s | CPU ms/request | p95 | Fetch |
| --- | ---: | ---: | ---: | ---: |
| Python 3.9 | 112 | 16.2 | 576 ms | 332 ms |
| Python 3.9, switch interval 0.5 ms | 105 | 21.1 | 620 ms | 245 ms |
| Python 3.9, switch interval 20 ms | 111 | 16.3 | 574 ms | 333 ms |
| Python 3.9, a page in one JSON text | 271 | 8.3 | 231 ms | 0.77 ms |
| Python 3.13 | 128 | 13.8 | 498 ms | 312 ms |
| Python 3.13, a page in one JSON text | 398 | 6.0 | 162 ms | 6.4 ms |
| Python 3.14t, without the GIL | 738 | 10.8 | 145 ms | 0.10 ms |

The `mixed` workload with `reading()`, with and without the GIL, by the size of the pool:

| Threads | Requests/s, 3.13 | Requests/s, 3.14t | p95, 3.13 | p95, 3.14t | Fetch, 3.13 | Fetch, 3.14t |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 158 | 224 | 488 ms | 250 ms | 0.08 ms | 0.05 ms |
| 4 | 291 | 644 | 204 ms | 97 ms | 4.2 ms | 0.06 ms |
| 8 | 121 | 792 | 483 ms | 88 ms | 65 ms | 0.08 ms |
| 40 | 128 | 738 | 498 ms | 145 ms | 312 ms | 0.10 ms |

The `slow_io` workload with `reading()`, in requests per second:

| Threads | Python 3.9 | Python 3.14t |
| ---: | ---: | ---: |
| 1 | 51 | 54 |
| 4 | 178 | 215 |
| 8 | 230 | 423 |
| 40 | 140 | 1,010 |

A separate probe, without the server, ran the page query in a loop on Python 3.13, in threads
with a connection each, and timed each row. Its results are not in the result files:

| Readers | Other threads | Queries/s | Median wait for a row |
| --- | --- | ---: | ---: |
| 1 thread | none | 10,725 | 0.002 ms |
| 4 threads | none | 677 | 0.009 ms |
| 40 threads | none | 154 | 10 ms |
| 1 thread | 4 that run Python only | under 1 | 78 ms |
| 40 processes | none | 87,446 | 0.003 ms |
| 40 threads, Python 3.14t | none | 95,129 | 0.003 ms |

With 1 reader and 4 threads that run Python only, the median wait for a row follows the switch
interval: 78 ms at 5 ms, 9.4 ms at 0.5 ms, and 2.4 ms at 0.05 ms.

### Concurrent reads findings

- **Python's lock (the GIL), not SQLite, makes the reads slow.** Python's `sqlite3` module lets
  the other threads run during each step of SQLite: once per row. After each step, the reading
  thread waits to take the GIL back. 40 processes read 87,446 queries a second, and 40 threads
  of a free-threaded Python 95,129. 40 threads with the GIL read 154.
- **Threads that run Python make each row wait for the switch interval.** A thread that runs
  Python, such as one that renders a page's HTML, gives the GIL up only when Python makes it,
  every 5 ms. A query of 0.08 ms then takes about 2 s.
- **Readers alone slow each other down too.** Each handover of the GIL wakes a thread through
  the operating system. 4 threads read 16 times fewer queries than 1 thread. The switch interval
  changes this little.
- **The cost grows with the steps of a query and the threads that run at once.** A page of 25
  rows in one JSON text takes one step: the `fetchall` falls from 332 ms to 0.77 ms. SQLite's
  JSON rounds real numbers to 15 digits, though: `0.1 + 0.2` gives `0.3`.
- **`connection()` moves the wait.** Its queries take turns, so a `fetchall` stays short, but
  each query waits for its turn: 229 ms with 40 threads.
- **A small pool helps the reads, and hurts the callbacks that wait.** With `reading()` and the
  GIL, 4 threads give the most requests in the `mixed`, `read` and `write` workloads. With the
  `slow_io` workload, 8 threads give the most: 230 requests per second, against 51 with 1.
- **Without the GIL, the effect goes.** On Python 3.14t, the requests per second grow with the
  threads up to 8, and a `fetchall` stays at 0.1 ms with 40. With `slow_io`, 40 threads give
  1,010 requests per second. The CPU time of a request grows with the threads, from 5.0 ms to
  10.8 ms, as more of them run at once.
- **ComposeUI's large tables read this way.** The windows of a `SqliteSource` read through
  `reading()`, row by row.

### The Python time of a request

[Issue #519](https://github.com/ehmoussi/composeui/issues/519) profiled the requests of the
`mixed` workload with `connection()`, at `977ee85e`, on Python 3.9. A script outside the
repository sent them to the app in the server's process, one at a time, without Uvicorn. It
timed the CPU of each stage. Its results are not in the result files:

| Stage | CPU ms/request | Share |
| --- | ---: | ---: |
| SQLite's queries, most of it the project's summary | 3.47 | 64% |
| `render_dirty`, nearly all of it the table | 0.94 | 17% |
| The event loop: the middlewares, the routing, the form, gzip, the hop to the thread pool | 0.73 | 13% |
| The rest of the event: the session's lock, `PostOrder`, the callback, setting `rows` | 0.30 | 6% |
| All | 5.45 | |

ComposeUI's own Python takes about 1.9 ms of a request, and the table of 25 rows half of it.
Under `cProfile`, no middleware took more than 0.2 ms. The server's CPU time per request,
6.55 ms with 1 thread, also holds Uvicorn's HTTP.

Two changes made the table faster: "Escape the values of the web backend's HTML faster", and
"Write a web table's rows of plain text in one step". The `mixed` workload with `connection()`,
on Python 3.9, before and after them, the mean of 2 runs each:

- [`results/concurrent-reads-977ee85e.json`](results/concurrent-reads-977ee85e.json): before;
- [`results/concurrent-reads-plain-rows.json`](results/concurrent-reads-plain-rows.json): after,
  measured on the pull request's branch.

| Threads | Requests/s, before | Requests/s, after | CPU ms/request, before | CPU ms/request, after | p95, before | p95, after |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 160 | 192 | 6.55 | 5.49 | 348 ms | 277 ms |
| 4 | 157 | 188 | 7.15 | 5.93 | 357 ms | 290 ms |
| 40 | 157 | 189 | 7.15 | 5.91 | 520 ms | 434 ms |

Every run passed its checks.

### Concurrent reads limits

- **One machine.** The results come from WSL2, with 2 runs of each case. The client and the
  server share the machine. Windows is not measured.
- **Python 3.14t against 3.13.** The server was not measured on Python 3.14 with the GIL. The
  probe gave the same times on Python 3.9, 3.13 and 3.14 with the GIL.
- **The web extra only.** The free-threaded runs installed the `web` extra, without Qt, VTK
  or Polars.
- **One step of the probe is not explained.** A `time.sleep(0)` in place of each row also lets
  the other threads run, but costs about 20 times less than a row of SQLite.
- **Without a browser.** The times leave out the browser's work.

## The heat sink study benchmark

[`simulation/measure.py`](simulation/measure.py) measures a small web app that runs long
calculations, the same one written with several frameworks. The user fills in a form, starts a
study of 304 points, and follows it on the page. [`simulation/SPEC.md`](simulation/SPEC.md)
describes the app, and [`simulation/acceptance.py`](simulation/acceptance.py) checks that each
version does it.

These results compare three versions. They show what the event stream of
[pull request #840](https://github.com/ehmoussi/composeui/pull/840) changes: the server tells an
open page when something changed, so the page no longer asks every 0.3 s during a long job.

- **Before:** ComposeUI at `3a7e0860`, without the stream.
- **After:** ComposeUI at `bad6e231`, with the stream. It is merged as `6ac963f93`, after a small
  change of `push.py` that was not measured.
- **React:** the app of [`simulation/apps/react`](simulation/apps/react), with FastAPI and a
  WebSocket.

### Run the heat sink study benchmark

Each app's `setup.sh` installs it first. The script runs the apps in turn, in headless Chromium:

```bash
cd benchmarks/simulation
uv run measure.py --apps apps/composeui-0-7-0 apps/react --repeat 3 --output results.json
```

The two ComposeUI versions are copies of `apps/composeui-0-7-0`, with ComposeUI installed from each
commit. Both needed the same change in `app.py`, as the page's width has moved since 0.7.0: `width
= cui.PageWidth.FULL` became `web = cui.WebPage(width=cui.PageWidth.FULL)`.

### Heat sink study results

The results come from a virtual machine with 4 processors at 2.3 GHz and 16 GB of memory, on
2027-01-02, with Python 3.12.3, Starlette 1.11.2, uvicorn 0.58.0 and Chromium 148:

- [`results/simulation-bad6e231.json`](results/simulation-bad6e231.json): three runs of each
  version, "before" measured first;
- [`results/simulation-bad6e231-after-first.json`](results/simulation-bad6e231-after-first.json):
  three more runs, "after" measured first, to see whether the order matters;
- [`results/simulation-requests-bad6e231.json`](results/simulation-requests-bad6e231.json): the
  requests of one study with one page open, counted three times for each ComposeUI version.

In the first two files, `runs` holds each run, and `summary` the medians of its file. This table
gives the median of the six runs, then the lowest and the highest:

| Measure | Before | After | React |
| --- | ---: | ---: | ---: |
| An input at rest | 16 ms (13–18) | 17 ms (15–20) | 3 ms (2–3) |
| An input during a study | 11 ms (10–14) | 11 ms (10–12) | 3 ms (2–3) |
| An input during ten studies | 305 ms (191–488) | 86 ms (53–146) | 6 ms (4–7) |
| A click on "Run" | 17 ms (16–17) | 17 ms (16–17) | 36 ms (34–40) |
| A click on "Stop" | 75 ms (74–79) | 75 ms (74–77) | 65 ms (53–72) |
| Bytes of a study | 226 kB (219–239) | 149 kB (145–150) | 124 kB (124–124) |
| A study alone | 24.7 s (23.5–27.2) | 25.7 s (24.3–27.0) | 25.9 s (25.3–27.1) |
| Ten studies at once | 57.0 s (49.6–68.4) | 64.4 s (50.8–69.0) | 82.8 s (66.6–96.6) |
| The server's CPU time, a study alone | 24.9 s (23.6–27.5) | 25.8 s (24.5–27.2) | 25.9 s (25.3–26.9) |
| The server's CPU time, ten studies | 223 s (190–271) | 246 s (195–266) | 229 s (198–253) |
| Memory, one page | 74 MiB (74–75) | 74 MiB (74–75) | 95 MiB (95–95) |
| Memory at the most, ten studies | 246 MiB (245–247) | 247 MiB (246–247) | 128 MiB (128–128) |

The requests of one study, in each of the three counts:

| Requests | Before | After |
| --- | ---: | ---: |
| `/_composeui/jobs` | 65, 65, 67 | 30, 29, 29 |
| All | 69, 69, 71 | 36, 35, 35 |

### Heat sink study findings

- **Half the requests, and a third fewer bytes.** After 2 seconds, the page asks about once a
  second, when the job reports its points.
- **Inputs are about 3.5 times faster while ten studies run.** The slowest run with the stream is
  faster than the fastest one without it. The fewer requests are the likely reason, not checked.
- **No slowdown of the studies is shown, and a small one is not excluded.** The medians are higher
  with the stream, but the runs overlap. In the second file, the gap is about 2%.
- **React answers an input faster.** Its page draws the section without a request. ComposeUI's
  server does it, and shares the processors with the studies.
- **Ten studies end sooner with ComposeUI, and take more memory.** The ComposeUI app starts a
  process for each study. The React app has at most one for each processor.

### Heat sink study limits

- **One machine.** The server, the studies and the browsers share it. Ten studies take from 51 to
  69 s with the same code.
- **Not the same server libraries.** The React app installs uvloop and httptools, and the ComposeUI
  apps don't.
- **The requests of React are not counted.** Its page gets the points through a WebSocket.
- **The script that counted the requests is not in the repository.**
