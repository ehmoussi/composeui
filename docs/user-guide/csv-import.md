# Importing CSV data

A table of a [SQLite database](sqlite-model.md) can import CSV data from a file or a URL. These
sections cover the table, its sources of CSV data, and how it finds the CSV dialect.

## A CSV table

A `CSVSqliteTable` imports CSV data into a table of the model. An `attrs` row class gives
the table its columns: the table converts each CSV row into the class before it inserts
it. So the converters, defaults, factories, and validators of the class apply.

```python
from datetime import datetime
from io import StringIO

import attrs

import composeui as cui


@cui.define_csv_row
class Reading:
    recorded: datetime = cui.csv_field(name="Recorded", date_format="%d/%m/%Y %H:%M")
    value: float = cui.csv_field(name="Value", validator=attrs.validators.ge(0))
    station: str = cui.csv_field(name="Station", default="unknown")


class Readings(cui.CSVSqliteTable, row_type=Reading, name="reading"):
    pass


class ReadingDatabase(cui.SqliteDatabase):
    readings = cui.table(Readings)


class ReadingModel(cui.DatabaseModel):
    study = cui.per_session(ReadingDatabase)


model = ReadingModel()
try:
    text = StringIO("Recorded;Value\n25/10/2026 17:00;12.5\n")
    for count in model.study.readings.fill(text, delimiter=";", batch_size=1000):
        print(f"Submitted {count} rows")
    source = model.study.readings.source(headers={"recorded": "Recorded at", "value": "Value"})
    print(f"Source contains {source.count()} rows")
finally:
    model.close()
```

- **The row class.** `@define_csv_row` applies `attrs.define` with its default options. It
  also tells type checkers that `csv_field` declares a field, not a default value.
  `csv_field(name="Header")` gives the CSV header of the field. A row class with
  `@attrs.define` also works when the app runs, but a type checker then reads each
  `csv_field` as a default value.
- **Type checks with mypy.** Turn on the plugin of ComposeUI:

  ```toml
  [tool.mypy]
  plugins = ["composeui.mypy"]
  ```

  Install mypy yourself: ComposeUI does not import it when the app runs. The plugin gives
  mypy the CSV fields, as attrs fields, and the types of converters such as `str.strip`.
  So mypy checks the arguments of the class as attrs builds them: with their converters,
  defaults, factories, aliases, and `init=False` fields.
- **Columns.** Each field is a column of the same name. The CSV header of a column is its
  `csv_field` name, else its field name: plain `attrs` fields work too.
  - The types of the fields are `str`, `int`, `bool`, `float`, `bytes`, `decimal.Decimal`,
    `datetime.date`, and `datetime.datetime`, or an `Optional` of one of them.
  - An `Optional` field accepts SQL `NULL`. The other fields are `NOT NULL`.
  - An empty cell is the text `""`, which a number or date field refuses, even an `Optional`
    one. A converter makes it `None`:
    `csv_field(name="Value", converter=lambda text: float(text) if text else None)`.
  - A default fills a column that the CSV data does not have, not an empty cell.
  - A computed field (`init=False`) is stored too.
  - The table has no primary key. Use SQLite's `rowid` to identify a row.
- **Indexes.** The table has no index by default. Set `indexes` to the SQL script that creates
  them. Do not set `create`: the table builds it from the row class.

  ```python
  class Readings(cui.CSVSqliteTable, row_type=Reading, name="reading"):
      indexes = "CREATE INDEX reading_station ON reading(station);"
  ```

  A [study](core-concepts.md#studies) saved without an index no longer matches the table. To open
  it, raise the database's `schema_version` and add a migration that creates the index (see
  [The database in a study](sqlite-model.md#the-database-in-a-study)).
- **A source for a large table.** `model.study.readings.source()` gives a
  [`SqliteSource`](../widgets/large-tables.md#rows-in-sqlite) of the rows, for a `SourceTableView`.
  - The types of its columns come from the row class, and their headers are the CSV
    headers.
  - `headers={"field": "Label", ...}` selects, orders, and labels the columns. An unknown
    field raises `KeyError`.
  - The source identifies the rows by SQLite's hidden row id, and follows the table's
    `changed` signal. When the fields take all three names of the row id (`rowid`,
    `_rowid_`, and `oid`, in any case), `source()` raises `ValueError`.
  - For a query of your own, or a key of your own, build a `SqliteSource` yourself.
- **Conversion.** A field without a converter goes through the `cattrs` converter of the
  views. `csv_field` passes the options of `attrs`, such as `converter`, `validator`,
  `default`, and `factory`. Give a converter for other values, for example to turn "yes" and
  "no" into booleans. The validators run after the conversion.
- **Dates.** `date_format` reads the text with `datetime.strptime`. The field gets a `date`
  or a `datetime`, as its annotation says. Without a format, the text is ISO 8601.
  - A field with a `date_format` must be a `date` or a `datetime`. The mypy plugin refuses
    another type, and the table refuses it when Python defines it.
  - A field has a `date_format` or a `converter`, not both.
  - SQLite keeps the dates as ISO 8601 text. A time zone offset that the format reads is
    kept.
- **Input.** `fill` reads an iterable of lines of text, which you open and close. Open a
  file with `newline=""` and its encoding. To import a file, use
  [`fill_from_file`](#csv-files), which opens and closes it. To import a URL, use
  [`fill_from_url`](#csv-urls). The other keyword arguments, such as `delimiter` and
  `fieldnames`, go to `csv.DictReader`.
- **Progress and transactions.** `fill(text, batch_size=100_000, limit=None)` follows the
  rules of [`insert_batches`](sqlite-model.md#read-and-write-rows): it yields the rows sent so
  far, and commits all the batches together once the loop reads it to the end. `limit` sets the
  number of rows to import. `fill` does not close the input. In a job that reports its progress
  between two batches, see [what a callback can read](sqlite-model.md#write-from-a-job). The same
  section says how to read two imports in turn in one job.
- **Invalid rows.** An error of conversion or of validation (`ValueError` or `TypeError`)
  becomes a `RefusedError`, caused by the original error. The whole import rolls back,
  with the batches before it, unless it is
  [read in turn with another](sqlite-model.md#write-from-a-job) without a `connection()` block.
  In a callback, `self.refusing(...)` shows the refusal. In a [job](threads.md), let it reach
  `job.failed`, and show it in the callback of that signal.
  An empty or wrong row class is an error of the code, not a refusal.
- **Studies.** A CSV table is part of the study, like the other tables. After Open or a
  reload, build the sources again from the table's `changed` signal: the study does not
  save them with the views. Use the rows that the study holds: do not import them again.

## CSV files

`fill_from_file(path, ...)` imports a CSV file, plain or gzip. The path is a string or a
`pathlib.Path`, absolute or from the current folder. The method tells a gzip file by
its content, not by its suffix:

```python
from contextlib import closing

model = ReadingModel()  # the model of the first example
try:
    with closing(
        model.study.readings.fill_from_file("readings.csv.gz", sniff=True, batch_size=1000)
    ) as batches:
        for count in batches:
            print(f"Submitted {count} rows")
finally:
    model.close()
```

- `encoding="utf-8"` sets the encoding of the text. `batch_size`, `limit`, and the CSV
  options are those of `fill`.
- The method adds the rows to the table, and follows the transaction rules of `fill`.
  Closing it early closes the file, and rolls the import back.
- An error of the file, of the decompression, or of the decoding goes to the caller. A
  missing file raises `FileNotFoundError`.

## CSV URLs

`fill_from_url(url, ...)` imports CSV data from an HTTP, HTTPS, or file URL. It tells gzip
data by its content, also without a `.gz` suffix. It reads no other compression:

```python
from contextlib import closing
from pathlib import Path

model = ReadingModel()  # the model of the first example
url = Path("readings.csv.gz").resolve().as_uri()  # or an https:// URL
try:
    batches = model.study.readings.fill_from_url(url, delimiter=";", batch_size=1000)
    with closing(batches):
        for count in batches:
            print(f"Submitted {count} rows")
finally:
    model.close()
```

- `encoding="utf-8"` sets the encoding of the text. `timeout=30.0` is the time, in seconds,
  that each read of the socket waits, not the time of the whole download. `batch_size`,
  `limit`, and the CSV options are those of `fill`.
- The method adds the rows to the table, and follows the transaction rules of `fill`.
  Closing it early closes the response, and rolls the import back.
- It keeps no copy of the download, and imports the rows again into a table that already
  has them.

To read CSV data from a URL without importing it, use `open_csv_url` from the same module.
It keeps the newlines for the CSV reader, and closes the text and the response at the end
of the block:

```python
import csv

import composeui as cui

with cui.open_csv_url(url) as text:  # `url` as in the previous example
    print(next(csv.DictReader(text, delimiter=";")))
```

- An error of the network, of the decompression, or of the decoding goes to the caller. An
  error of conversion or of validation in `fill_from_url` becomes a `RefusedError`, as in
  `fill`. Without `allowed`, a URL of another scheme raises `ValueError`.
- **Without `allowed`, give these functions trusted URLs only.** They then accept every host,
  follow redirects, and read local files.

### A URL from a user

When a user types the URL, give `allowed` to `fill_from_url` or `open_csv_url`. It names what the
app accepts:

```python
import composeui as cui

ALLOWED = cui.AllowedUrls(hosts={"data.example.org"}, follows_redirects=True)
```

- **`hosts`** holds the host names, compared without case. An address with a user name or a
  backslash is refused.
- **`schemes`** holds the schemes, `{"https"}` by default. A `file` URL is always refused.
- **`ports`** holds the ports allowed beside the scheme's own, 80 and 443. It is empty by default,
  so `https://data.example.org:6379/` is refused.
- **`follows_redirects`** is `False` by default, so a redirect is refused. When it is `True`, each
  redirect must lead to an allowed address.

A URL outside these rules raises `RefusedError` before the request is sent. The rules check names,
not addresses: an allowed host must not lead to your internal network through its DNS.

A download takes time: run it in a [job](threads.md). The
[Uber pickups example](../../src/examples/uberpickups.py) imports its CSV with
`fill_from_url`, and shows the count of rows in a
[reusable loading task](tasks.md#reusable-loading-tasks).

## CSV dialect detection

`sniff=True` makes `fill_from_file` and `fill_from_url` find the CSV dialect, such as the
delimiter, with `csv.Sniffer`.

- **The sample.** `sniff_sample_size=8192` is the number of characters that the sniffer
  reads, after the decompression and the decoding. For long headers or rows, give a larger
  sample, for example `sniff_sample_size=65536`. With `sniff=True`, a size that is not
  positive raises `ValueError`. Without it, the size is ignored.
- **A file from a user.** Keep the default size, or a smaller one. The sniffer's time grows with
  the square of the size, and it stops every thread of the server while it runs. On a crafted
  file, it took about 0.3 s for 8192 characters, and 18 s for 65536.
- **No seek.** The import reads the sample again from memory, with its partial lines and
  its quoted newlines. So an HTTP stream works too. The sample can read past the rows of a
  batch or of `limit`, but the import keeps only the rows asked for.
- **Your options win.** `delimiter`, `quotechar`, and `dialect` replace what the sniffer
  finds. Without `sniff=True`, the import reads commas, or the options that you give.
- **The header.** The sniffer does not guess whether the first row is a header: the first
  row names the columns, unless you give `fieldnames`.
- **When it fails.** When the sniffer finds no dialect, the import raises a `RefusedError`.
  Its message says to give a larger sample, or to turn sniffing off and give the CSV
  options. A larger sample can help, but the sniffer can still guess wrong. For a known
  format, leave sniffing off and give its options.
- **Errors.** An import with sniffing rolls back as one without: on an error, or when the
  loop stops early.

## A frame or a Parquet file

`fill_from_frame`, from `composeui.core.dataframesource`, imports the rows of a dataframe into a
`CSVSqliteTable`. The app reads a Parquet file with its own library, such as Polars or pandas, so
ComposeUI needs no Parquet reader. The example uses Polars (`pip install polars`):

```python
import contextlib
from pathlib import Path

import polars as pl

import composeui as cui


@cui.define_csv_row
class Reading:
    name: str
    value: float


class Readings(cui.CSVSqliteTable, row_type=Reading, name="readings"):
    pass


def read_parquet(readings: Readings, path: Path, job) -> None:
    frame = pl.read_parquet(path)
    with contextlib.closing(cui.fill_from_frame(readings, frame)) as batches:
        for count in batches:
            if job.is_canceled:
                return
            job.report_progress(count)
```

- **Columns.** A column gives the field whose CSV header it names: its `csv_field` name, else its
  field name. The import ignores the other columns.
- **Values.** A date stays a date, and a field's `date_format` is not used for it. A missing
  value gives `None`, including `NaN`, `NaT`, and `pd.NA`. A value converts only when nothing is
  lost: `2.0` fits an `int` field, and a date and time at midnight fits a date field. So `1.9`
  in an `int` field raises `RefusedError`, as a row class that refuses a value does.
- **Speed.** The frame's library checks the columns, not Python row by row. Python checks each
  row in these cases:
  - the row class has a converter, its own `__init__`, or an `__attrs_post_init__` method;
  - a field has a validator other than `attrs`' `ge`, `gt`, `le` and `lt`, alone or in `and_`
    and `optional`;
  - the table defines its own `row_parameters`;
  - a column needs a conversion, such as text in a number field;
  - the frame has no column for a field with a validator or a `factory`.

  The import refuses the same rows, with the same messages, in both ways. When the frame's
  library checks the columns, an import that refuses a row refuses it before its first count.
- **Transactions.** The import works as `fill` does: exhaust the generator to commit, and close
  it to roll back.
- **Memory.** The whole frame stays in memory during the import, and a lazy frame is collected
  first. The rows reach SQLite in batches, but the file is not read in batches. For a file larger
  than the memory, read it in parts with its library, and give the rows to
  `CSVSqliteTable.fill_rows`.

`fill_rows` takes any iterable of rows, each a dictionary by CSV header. It follows the same rules.

A frame can also stay a frame: [`DataFrameSource`](../widgets/large-tables.md#rows-in-a-dataframe)
shows it in a large table without SQLite.
