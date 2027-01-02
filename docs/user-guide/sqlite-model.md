# A SQLite model

Views hold what is shown. Some data has many rows, relations between them, and queries over
them, for example runs and their results, or a catalog of parts. This data belongs in a
SQLite database of the app's own, with its own schema and SQL. A `SqliteDatabase` declares
its tables. A `DatabaseModel` declares the database with `per_session`: each user works on
a copy of their own, which the [study](core-concepts.md#studies) saves and opens.

```python
import attrs

import composeui as cui


@attrs.define
class Run:
    id: int
    radius: float


class Runs(cui.SqliteTable):
    create = "CREATE TABLE run(id INTEGER PRIMARY KEY, radius REAL NOT NULL);"

    def add(self, radius: float) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO run(radius) VALUES (?)", (radius,))

    def above(self, radius: float) -> list[Run]:
        return self.fetch(Run, "SELECT * FROM run WHERE radius > ?", (radius,))


class PipeDatabase(cui.SqliteDatabase):
    runs = cui.table(Runs)


class PipeModel(cui.DatabaseModel):
    study = cui.per_session(PipeDatabase)
```

Give the model to the app:
`run(PipeMainView, build_model=PipeModel, setup_model=PipeMainView.connect_model)`.
A `ModelApplication` (`QtModelApplication`, `TextualModelApplication`,
`WebModelApplication`) takes them by keyword: `build_main_view=`, `build_model=`, and
`setup_model=`. Callbacks that ask for `model` reach the
tables through the database (`model.study.runs.add(...)`).

A `DatabaseModel` declares at most one `per_session` database,
and no table of its own: the tables go in the `SqliteDatabase`. The study saves the
database as a file named after the model's attribute, `study.sqlite` here. Give
`data_name` to keep another name, such as the `data.sqlite` of the studies saved before
ComposeUI had `DatabaseModel`: `per_session(PipeDatabase, data_name="data.sqlite")`.

[`src/examples/pipecatalogue.py`](../../src/examples/pipecatalogue.py) is a whole app on such a
model, on every backend (`uv run --extra pyside6 python -m examples.pipecatalogue --backend qt`):

- The database checks the pipes of a catalog as a form in a
  [sidebar](../widgets/organizing-the-window.md#sidebar) adds them.
- A [list of views](../widgets/tabs-and-panes.md#a-list-of-views) shows an expander per pipe,
  beside a tree of the pipes by material.
- A filtered query lists the pipes, with their mass from a SQL view that joins them to their
  material.
- Each pipe has an installation date, picked with a `FormDateInputView`, which the list can
  filter by. Studies saved before the date column existed get the column when they open,
  through a [migration](#the-database-in-a-study).

## Read and write rows

The methods of a table read and write its rows in SQL, on a connection of the database.

- **Transactions.** `with self.connection() as db:` commits once the block ends, and rolls
  back if the block raises. A block inside another block joins it. The threads take turns
  on the database's connection.
- **Separate reads.** `with self.reading() as db:` gives a connection that only reads, and takes no
  turn: it neither waits for a write nor holds one up. It reads the rows committed, not those of a
  transaction still open. The connection is reused: read each query's rows to the end in the block,
  else the next reader sees the rows as they were when the query started. A large table's
  [`SqliteSource`](../widgets/large-tables.md#rows-in-sqlite) reads its rows this way.
- **Settings.** The database's `pragmas` is set on the connection of every study, because
  SQLite keeps these settings per connection, not in the file. Foreign keys and recursive
  triggers are on. `synchronous` is off, because the database is a scratch copy and the study
  file is written separately. The journal is `WAL`, so that `reading` reads during a write; the
  study file is saved in SQLite's default journal. Override `pragmas` to change them
  (`pragmas = {**SqliteDatabase.pragmas, "cache_size": -64000}`).
- **Typed rows.** `fetch` and `fetch_one` turn rows into `attrs` instances through the
  `cattrs` converter of the views. `fetch_column` gives the first column of a query, for
  example a list of names. `as_parameters(row)` gives the fields of an instance as the named
  parameters of a query.
- **NumPy's numbers.** An integer, a float or a truth value of NumPy goes in a query as Python's.
  This holds for every connection of `sqlite3` in the app's process. A type that has an adapter of
  the app's own keeps it. An array has no such form: write its `tolist()`.
- **Batch inserts.** `insert_batches(sql, rows, batch_size=100_000, limit=None)` inserts
  `rows`, an iterable of the positional or named parameters of `sql`, a batch at a time.
  - It is a generator. After each batch, it yields the number of rows sent so far, the last
    batch included. When the SQL ignores a row, this is not the number of rows inserted.
  - `limit` sets the number of rows to read, and reads no row past it. A `limit` of 0 reads
    none, and `None` reads all of them. `batch_size` is positive, and `limit` is not
    negative.
  - All the batches are one transaction. Read the generator to the end to commit them.
    When the loop can stop early, wrap the generator in `contextlib.closing`: closing it
    rolls the transaction back.
  - The transaction stays open between two batches, so keep the loop's own work short, for
    example a progress report.
  - Inside a `connection()` block, the batches join its transaction. The block commits
    them, and an exception out of it rolls them back.
  - To read two generators in turn, put both in one `connection()` block: see
    [two imports read in turn](#write-from-a-job).
  - `db=db` inserts on a connection that you give. The generator then never commits, rolls
    back, or closes it. Take it from the table's `connection()`, so that the table emits
    `changed`.
- **New names.** `unique_name(db, "run", "name", "Run")` gives "Run", or else "Run 2",
  "Run 3", and so on: the first name that the column does not hold, whatever its case. Use it
  for a row that the user adds, then renames.
- **Refusals.** When a constraint fails, the transaction is refused: `connection()` raises a
  `RefusedError` (`composeui.core.model`). Its message is the table's message for the
  constraint, from `refusals`, else the message of SQLite. `refusals` maps a part of the
  SQLite message to a message, for example
  `{"thin_wall": "its wall must be thinner than its radius"}`.
  A view shows the refusal in a [notification](main-view.md#notifications) with
  `with self.refusing(self.tr("Can't add the pipe: {error}")):`. The message is translated
  too: the catalog check finds the `refusals` of a table in the module of a view. In a
  `cell_edited` or `record_edited` callback, the edit is refused as well.
- **Refreshing views.** The `changed` signal of a table is emitted after a commit that
  changed rows through the table, and after New and Open, once the views are loaded. So the
  views that show the rows can follow. Connect it in `setup_model(main_view, model)`. The
  app calls `setup_model` once the main view and the model are built, and on the web for
  each session. A method of the main view keeps the connection beside the views that it
  refreshes. A view's method that asks for `model` gets it, and `now=True` shows the rows
  right away:

  ```python
  def connect_model(self, model: PipeModel) -> None:  # PipeMainView's
      model.study.runs.changed.connect(self.show_runs, now=True)
  ```

## The database in a study

The database goes with the study: New, Open and Save act on both.

- **Studies.** New starts an empty database. Save and Open (and `-f`) save and open the
  state of the views and the database together, as a zip archive with the app's `extension`.
  The database is a scratch copy in a temporary file. So the user's file changes only
  when the user saves it, and a failed save leaves the file whole. Opening checks everything
  first. When a file does not fit, the study stays as it was, and a notification says why.
- **Versions.** Raise the database's `schema_version` with every change to the tables. Add
  the step from the previous version to its `migrations` (`{1: add_stress_column}`). When the
  user opens a study saved by an older version, the database is brought up to date. A study
  saved by a newer version is refused.
- **Opened databases are checked.** A study can come from anyone, such as a web upload or
  an email. Its database must be made as a new one is: the same tables with the same
  columns, and the same views, triggers, and indexes, with the same SQL. Otherwise it is
  refused, because a view or a trigger in the file would run in the app. So each migration
  must leave the database as a new one at its version. For example, it recreates a view from
  the same SQL as `create`. The `CHECK` and `REFERENCES` of a table are not compared,
  because `ALTER TABLE ... ADD COLUMN` cannot add all of them. Opening a database, its
  migrations included, stops after `open_time_limit` seconds (30 by default).
- **On the web,** the database of each session is deleted with the session.

## Write from a job

A long computation can write its rows as it goes.

- **Writing from a job.** The function of a [job](threads.md) can write to
  the tables: the database's lock lets one thread at a time use the connection. After a commit,
  `job.call_on_main_thread` delivers the `changed` signal with the same
  [threading rules as other job callbacks](threads.md#how-jobs-behave). New and Open drop the
  jobs before they replace the database. Check `job.is_canceled` in the transaction that
  writes, so a canceled job never writes into the next study:

  ```python
  def sweep(job: cui.Job[int], model: PipeModel, radii: list[float]) -> int:  # in its thread
      for count, radius in enumerate(radii):
          with model.study.runs.connection():
              if job.is_canceled:
                  return count
              model.study.runs.add(radius)  # joins the transaction
      return len(radii)
  ```

- **A lock of the app.** On the web, a job that writes to a table waits for the page after the
  commit, to emit `changed` there. Don't let a job write while it holds a lock of your own, such as
  a `threading.Lock`, that a callback takes too. The callback holds the page and waits for the lock,
  and the job holds the lock and waits for the page: neither ever ends. ComposeUI can't detect it,
  because Python doesn't say which thread will release a lock. Release the lock before the write,
  and before `report_progress`:

  ```python
  def solve(job: cui.Job[None], model: PipeModel) -> None:  # in its thread
      with solver_lock:  # the callback of a Stop button takes it too
          radius = run_solver()
      model.study.runs.add(radius)  # emits `changed`: not in the block above
  ```

- **Two imports read in turn.** A job can read two `insert_batches` in turn, for example to show one
  progress for two files. The two write on the same connection, so they share one transaction. Put
  them in one `connection()` block of the database, which commits both once they are over. Without
  the block, the import that starts first commits what both have written when it ends. If the
  other goes on:
  - Its last rows are committed only by the next query, and its table emits no `changed` until then.
  - After an error, a part of the rows stays in the database.

  The same rule applies to the `fill` methods of a [CSV table](csv-import.md).

  ```python
  from __future__ import annotations

  from itertools import zip_longest

  import composeui as cui


  class Pipes(cui.SqliteTable):
      create = "CREATE TABLE pipe(name TEXT NOT NULL);"


  class Nodes(cui.SqliteTable):
      create = "CREATE TABLE node(name TEXT NOT NULL);"


  class Network(cui.SqliteDatabase):
      pipes = cui.table(Pipes)
      nodes = cui.table(Nodes)


  class NetworkModel(cui.DatabaseModel):
      study = cui.per_session(Network)


  def import_network(
      job: cui.Job[None, int], model: NetworkModel, pipes: list[str], nodes: list[str]
  ) -> None:
      with model.study.connection():  # commits both imports, or none
          pipe_batches = model.study.pipes.insert_batches(
              "INSERT INTO pipe VALUES (?)", ((name,) for name in pipes), batch_size=2
          )
          node_batches = model.study.nodes.insert_batches(
              "INSERT INTO node VALUES (?)", ((name,) for name in nodes), batch_size=2
          )
          for step, _ in enumerate(zip_longest(pipe_batches, node_batches), start=1):
              job.report_progress(step)


  main_view, model = cui.MainView(), NetworkModel()
  main_view.jobs.start(import_network, model, ["P1", "P2"], ["N1", "N2", "N3", "N4", "N5"])
  main_view.jobs.wait()
  with model.study.reading() as db:  # the rows committed
      count = db.execute("SELECT count(*) FROM node").fetchone()[0]
  print(count)  # 5
  model.close()
  ```

- **Callbacks during a long write.** While a job writes in a transaction, a callback that uses
  `connection()` waits for it, and the window or the page waits too. `fetch`, `fetch_one` and
  `fetch_column` use `connection()`.
  - Write a job's rows in its function, not in a callback of its `progress`.
  - [Disable](tasks.md#disable-views-while-a-task-runs) the views that write to the database while
    the job runs: `task.disables(...)`.
  - Read in a callback with `reading()`, which waits for no transaction. It gives the rows
    committed, not those that the job is writing:

  ```python
  def show_count(main_view: PipeMainView, model: PipeModel) -> None:
      # connected to a button's `clicked`; `count` is a `LabelView`
      with model.study.runs.reading() as db:
          (count,) = db.execute("SELECT count(*) FROM run").fetchone()
      main_view.count.text = f"{count} runs"
  ```

- **A wait that would never end.** On the web, a job waits for the page when it calls
  `report_progress` or `call_on_main_thread`. In a transaction, such as in the loop over
  `insert_batches` or `fill`, it holds the database meanwhile. A callback that then uses
  `connection()` would wait for the job, and the job for the callback, for ever. Its query raises a
  `RuntimeError` that says so: the callback stops there, and the job goes on. A `progress` callback
  of another job runs in that job's function: the error then fails that other job. The same error
  stops a callback when two pages with `shared` databases wait for each other: each one's callback
  uses the database that the other one's job holds. The rest of both pages goes on. If the user
  saves the study at that moment, the callbacks of Save's `triggered` run, but the study isn't
  saved: the main view doesn't emit [`saved`](saving-and-loading-state.md#react-to-a-save), and a
  notification asks the user to try again.
- **Exits during a write.** When the app exits while a job writes to the database, the exit waits up
  to 5 s for the write, then interrupts it. The job's write then fails, and its transaction rolls
  back. A web server that stops waits in the same way for the jobs of the sessions that it closes. A
  crash or a kill leaves the database's temporary file. The next app that starts removes it, once
  the crashed process's folder is unchanged for a minute. A script that only builds a model, without
  an app, removes nothing.

[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) writes the points of a
study to its database from a job
(`uv run --extra pyside6 python -m examples.heatsink.study --backend qt`).

## A database shared by every session

A `per_session` database is the user's own: on the web, each session has a copy. Data that
every user reads and writes, such as the customers of a CRM, goes in a database that
`shared` declares instead. The process has one, which every session's model reaches:

```python
from pathlib import Path

import composeui as cui


class Customers(cui.SqliteTable):
    create = "CREATE TABLE customer(id INTEGER PRIMARY KEY, name TEXT NOT NULL);"

    def add(self, name: str) -> None:
        with self.connection() as db:
            db.execute("INSERT INTO customer(name) VALUES (?)", (name,))

    def names(self) -> list[str]:
        return self.fetch_column("SELECT name FROM customer ORDER BY id")


class Notes(cui.SqliteTable):
    create = "CREATE TABLE note(text TEXT NOT NULL);"


class Study(cui.SqliteDatabase):
    notes = cui.table(Notes)


class Crm(cui.SqliteDatabase):
    customers = cui.table(Customers)


class CrmModel(cui.DatabaseModel):
    study = cui.per_session(Study)  # each user's own, saved in the study
    crm = cui.shared(Crm, location=Path("crm.sqlite"))  # one for every user, kept in a file


alice, bob = CrmModel(), CrmModel()  # two sessions' models
alice.crm.customers.add("Ada")
print(bob.crm.customers.names())  # ['Ada']
alice.close()
bob.close()
```

- **One per process.** The first model built opens the database, and runs its `migrations`
  then, once. Each model's attribute is the session's handle on it, of the database's class.
  A session that ends lets it go: the shared database never keeps a session.
- **Not in the study.** Save and Open leave it out, and New leaves it alone. Its writes are not
  [unsaved changes](saving-and-loading-state.md#unsaved-changes).
- **A file, or a temporary one.** With `location`, the database is kept in that file across the runs
  of the app. SQLite then waits for the disk at each commit (`synchronous = NORMAL`). See
  [A new version of the app](#a-new-version-of-the-app) for its migrations. The process closes the
  file once no session holds it, such as between two tests. The next model opens it again, without
  `fill`. Without `location`, the database is a temporary file, deleted as the process ends, or
  after a crash, as an app starts again.
- **A file chosen as the model is built.** A callable `location` gives the file as each model
  is built, such as a file in a state folder that the app reads as it starts, or that each test
  sets: `shared(Crm, location=lambda: Path(os.environ["CRM_FOLDER"]) / "crm.sqlite")`. When
  the callable gives another file, the sessions built before keep the previous file. They and
  the new sessions don't see each other's writes.
- **Writes take turns.** The threads of every session take turns on its connection, as the
  threads of one session do. `reading` reads without waiting, during a write too.
- **Every session follows.** After a commit, the tables' `changed` is emitted at once in the session
  that wrote, as for a `per_session` database. A write runs no code of the other sessions, and costs
  the same however many sessions are open. Each other session emits the `changed` of the tables that
  changed within 2 seconds, on its own thread. It emits each table's `changed` once, however many
  writes were made since. What its callbacks change isn't an
  [unsaved change](saving-and-loading-state.md#unsaved-changes) of its user's. On Qt and Textual,
  the app has one session, which follows the writes of other threads made through another model, in
  the same way. On the web, the session emits them at its next request, such as a click. The server
  also tells the open page that another session wrote, and the page then asks. It asks most often at
  once, but no more than twice a second, and less often while more than 50 pages are open: every 2.5
  seconds at the least. A hidden tab asks by itself every 2 seconds, or less often when the browser
  slows it. So do the tabs past the third of one browser. An open page doesn't keep its session:
  after `session_idle` or `session_ttl` without the user's own request, the page stops asking and
  says so. It shows the changes at the user's next request. To keep the session while its page is
  open, see `MainView.keeps_live` in
  [Keep sessions on disk](../deploying/serving-the-app.md#keep-sessions-on-disk). A model that no
  app shows, such as in a test, emits them at `Jobs.wait`.
- **Not a sync of users' edits.** `changed` says that a table changed: the session reads it
  again. Two users can edit the same row: the last write wins, unless a constraint refuses it
  (`RefusedError`). To refuse a write based on rows that changed since the user read them,
  check a version column in the write's `WHERE`. Only the sessions of one process follow each
  other: another process that writes to the same file tells none of them.
- **Text that other users wrote.** A spreadsheet runs a cell that starts with `=`, `+`, `-` or
  `@` as a formula. A table's Export CSV writes a `'` before such a character, at the start of
  a text or after a `;` or a carriage return, so that the spreadsheet reads it as text (see
  [Export CSV](../widgets/large-tables.md#cells-selection-copy-and-export)). Ctrl+C copies the
  text as it is: check such text when a session writes it, if the users paste the rows in a
  spreadsheet.
- **One field per database.** A model that declares the same shared database twice is refused,
  and so is a file that two classes, or two `read_only` values, share. A shared database's
  tables are declared in its class or added in its `__init__`: `add_table` on a session's
  handle is refused.

### A new version of the app

A shared database kept in a file outlives a version of the app. When its `schema_version` is
higher than the file's, the first model built runs the `migrations`. Meanwhile, another process
can still run the previous version of the app, such as a window that a user left open:

```python
import sqlite3
from pathlib import Path

import composeui as cui


def add_email(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE customer ADD COLUMN email TEXT")


class Customers(cui.SqliteTable):
    create = "CREATE TABLE customer(name TEXT NOT NULL, email TEXT);"


class Crm(cui.SqliteDatabase):
    schema_version = 2
    migrations = {1: add_email}
    customers = cui.table(Customers)


class CrmModel(cui.DatabaseModel):
    crm = cui.shared(Crm, location=Path("crm.sqlite"))
```

- **The whole upgrade, or nothing.** All the migrations run in one transaction. When one fails, or
  when the process is killed, the file stays as it was, and the next start runs them again. When
  two processes open the file at once, one waits, then finds the file up to date. The wait is one
  minute at most: with a longer migration, the other process fails with `sqlite3.OperationalError`
  (`database is locked`). Start it again.
- **Disk space.** Until the commit, SQLite keeps each page that the migrations change in a file
  beside the database (`-wal`): changing every row of a 1 GB table takes about 1 GB more.
- **The first start.** When two processes make the file at once, the first one's is kept, and the
  other opens it. On a disk without hard links, such as some USB disks, one can still replace the
  other's file if both name it at the same instant.
- **What a migration can't do.** It doesn't end the transaction: `commit()` does nothing in it, and
  `rollback()` fails. `VACUUM`, which SQLite refuses in a transaction, fails too.
- **Foreign keys.** SQLite doesn't enforce them during the migrations, so that a migration can make
  a table again without losing the rows that refer to it. `ON DELETE CASCADE` deletes nothing
  either: a migration that deletes a row also deletes the rows that refer to it. If it leaves
  rows without the row they refer to, the upgrade is refused with `InvalidStateError`, and
  the file stays as it was. A database whose `pragmas` turn `foreign_keys` off isn't checked.
- **The previous version stops reading and writing.** Once another process upgraded the file, each
  read and each write of a process that opened it before raises `DatabaseVersionError`. A write in
  progress is rolled back. The process must restart with the new version of the app. This is so
  after any upgrade, also one that only adds a column, and when an older file replaces the
  file, such as a backup. A process that runs an earlier release of ComposeUI doesn't check the
  file: close it before the upgrade.
- **Don't commit in a block.** `connection` commits at the end of its block, once it has checked the
  version. A block that calls `db.commit()` or `db.executescript()` commits without this check. If
  the upgrade comes during that block, its write goes in the upgraded file.
- **The user is told.** When the app doesn't catch the error, Qt and the web show a notification
  that asks to restart the app, or to ask the person who runs it. A table that can't read its rows
  stays empty or incomplete. A web page that can't load says it in place of the page. Textual shows
  the notification for a job or another session's change. For another callback, it ends the app,
  with the message in the terminal. The log says it once for each file.
- **Your own message.** `DatabaseVersionError` is a `RefusedError`: a block of
  [`refusing`](../widgets/dialogs.md#buttons-and-checks-of-a-dialog) shows it as any other refusal.
  For a job, call `notify` from a callback of `failed`: it replaces the message.
- **An older app that starts** on the file of a newer version is refused, with `InvalidStateError`.

### Filled once, read-only

A database that every session reads, filled once, such as a large CSV file to query, declares
its rows in `fill`. With `read_only=True`, the sessions only read it:

```python
import contextlib

import composeui as cui

DATA_URL = "https://example.org/pickups.csv.gz"


@cui.define_csv_row
class Pickup:
    hour: int = cui.csv_field(name="Hour")


class PickupsTable(cui.CSVSqliteTable, row_type=Pickup, name="pickup"):
    def by_hour(self) -> list[int]:
        return self.fetch_column("SELECT COUNT(*) FROM pickup GROUP BY hour ORDER BY hour")


class Pickups(cui.SqliteDatabase):
    rows = cui.table(PickupsTable)

    def fill(self, job: cui.Job[None, int]) -> None:  # once, in a thread of its own
        with contextlib.closing(self.rows.fill_from_url(DATA_URL)) as batches:
            for count in batches:
                job.report_progress(count)


class PickupsModel(cui.DatabaseModel):
    pickups = cui.shared(Pickups, read_only=True)

    def load(self, job: cui.Job[list[int], int]) -> list[int]:  # a task's function
        self.pickups.ready(job)  # the first session fills it, the others wait
        return self.pickups.rows.by_hour()
```

- **`ready(job)` waits for the fill,** in a job's thread. The first session's `ready` starts
  `fill` in a thread of its own, and the others wait for it. Each job gets the fill's progress.
  Until its `ready` returns, a session's queries raise `RuntimeError`. A database without
  `fill`, and a `per_session` one, are ready at once.
- **Kept in a file.** With `location`, `fill` runs only when the file doesn't exist yet. It fills a
  new file beside it, renamed to `location` once `fill` is over. When two processes fill it at
  once, the first to end gives the file, and the other opens it. The next runs of the app open the
  file without `fill`. To fill it again, delete the file before the app starts.
- **Canceled or failed.** A job canceled stops waiting and raises `JobCanceledError`. When no
  job waits any longer, the fill's job is canceled: read `job.is_canceled`, or call
  `job.raise_if_canceled()`, to stop early. A fill that fails fails each job that waits for it.
  A fill that stops leaves no file, and the next `ready` fills again. `fill` runs for every
  session, so `job.call_on_main_thread` raises `CalledInJobError` in it, as in a
  [`@shared_data` load](shared-by-sessions.md#data-shared-by-the-sessions).
- **`forget()`** gives the next sessions a new database, filled again, for example after the
  data changed. The sessions that have the previous one keep it. Its file is deleted once the
  last of them ends. A database kept in a file (`location`) and a `per_session` one can't be
  forgotten.
- **Read-only.** `fill` writes, before any session reads. Then a write of a session raises
  `ReadOnlyDatabaseError`, and `connection()` reads as `reading` does. A file of the app that
  is read-only, such as reference data, opens without a write:
  `shared(Materials, location=Path("materials.sqlite"), read_only=True)`. It must be at the
  database's `schema_version`, as it can't be brought up to date.

### Record the app's users

Behind a login proxy, `MainView.user` gives the user of each session, a `User` (see
[Know the user behind a login proxy](../deploying/deploying-behind-a-proxy.md#know-the-user-behind-a-login-proxy)).
To keep a list of the app's users, record each user in a `shared` database. `setup_model`
gets the main view and the model of a session once both are built, so it can write the user
in the database:

```python
from pathlib import Path

import composeui as cui


class Users(cui.SqliteTable):
    create = (
        "CREATE TABLE app_user(id TEXT PRIMARY KEY, name TEXT, email TEXT,"
        " last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"
    )

    def record(self, user: cui.User) -> None:
        """Add the user, or update their name, their email and the time of their last session."""
        with self.connection() as db:
            db.execute(
                "INSERT INTO app_user(id, name, email) VALUES (?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET name = excluded.name,"
                " email = excluded.email, last_seen = CURRENT_TIMESTAMP",
                (user.id, user.name, user.email),
            )


class AppData(cui.SqliteDatabase):
    users = cui.table(Users)


class AppModel(cui.DatabaseModel):
    data = cui.shared(AppData, location=Path("app.sqlite"))


@cui.define_view
class AppView(cui.MainView):
    pass


def setup_model(main_view: AppView, model: AppModel) -> None:
    if main_view.user is not None:
        model.data.users.record(main_view.user)


if __name__ == "__main__":
    cui.run(
        AppView,
        build_model=AppModel,
        setup_model=setup_model,
        web_settings=cui.WebSettings(
            user_header="Remote-User",
            user_name_header="Remote-Name",
            user_email_header="Remote-Email",
        ),
    )
```

- **Each session records its user.** `setup_model` runs for each new session, not for each
  request. It runs again for a session that the server saved to disk and opens again. The row
  then gets the name and the email that the proxy gives now.
- **Key the records by `id`.** Give each record that a user writes their `main_view.user.id`,
  for example in a `created_by` column. A callback that writes the record gets `main_view` and
  `model` from `Signal.connect`. Never key the records by the name or the email: they can
  change.
- **Without a login, the app records no user.** On Qt and Textual, and on the web without
  `user_header`, `main_view.user` is None.

To import CSV data into a table of the database, see [Importing CSV data](csv-import.md).
