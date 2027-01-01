# Download

A `DownloadView` is a button that gives the user a file that the app makes, for example a
report. The web downloads the file in the browser. Qt and Textual ask where to save it.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The two-pipe summary has an Export CSV button](../images/guide/download-web.png) | ![The two-pipe summary has an Export CSV button, on Qt](../images/guide/download-qt.png) | ![The two-pipe summary has an Export CSV button, in a terminal](../images/guide/download-textual.png) |

`content` is a function of the app that makes the file. ComposeUI calls it at each click, so the
file holds what the app shows at that moment: rows that the user added after the app started are
in it. Set `content` to the function, not to its result:

```python
import composeui as cui


@cui.define_view
class ResultsView(cui.VerticalView):
    summary: cui.LabelView = cui.child(cui.LabelView, text="2 pipes")
    export: cui.DownloadView = cui.child(cui.DownloadView, text="Export CSV", filename="pipes.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self.pipes_csv

    def pipes_csv(self) -> bytes:
        return b"name,length\nFeed,12.5\nDrain,8.0\n"
```

- **`content`** makes the file. It returns the bytes, or the `Path` of a file that the app wrote.
  ComposeUI reads that file when the user saves it, and never deletes it. For a large file, it can
  return a `StreamContent` (see [Large files](#large-files)). To name the file at the click, it
  returns a `DownloadedFile` (see below). While `content` is `None`, a click gives nothing.
- **`filename`** is the name offered for the file. Only its last part counts: a folder before it
  is dropped.
- **`media_type`** says what the file holds, such as `"text/csv"`. When it is `None`, the type
  comes from the extension of `filename`.
- **`in_job`** runs `content` in a [job](../user-guide/threads.md), for a file that takes a while to
  make. The button stays disabled until the file is made. New and Open drop the job, and give no
  file.

If `content` raises an exception, with or without a job, an error notification says why. A
programming error, such as a `TypeError`, goes up instead, as it does in any
[job](../user-guide/threads.md#how-jobs-behave).

To name the file at the click, for example after the run that the page shows, `content` returns
a `DownloadedFile` instead. Its name and its media type replace `filename` and `media_type`:

```python
import composeui as cui


@cui.define_view
class RunView(cui.VerticalView):
    run: cui.LabelView = cui.child(cui.LabelView, text="run-1")
    log: cui.DownloadView = cui.child(cui.DownloadView, text="Download the log")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.log.content = self.run_log

    def run_log(self) -> cui.DownloadedFile:
        return cui.DownloadedFile(f"{self.run.text}.log", b"Run ended.\n", "text/plain")
```

In a job, `content` can't read the views, as the user can change them meanwhile. Set `prepare`
to a function that reads them at the click, on the main thread. It returns a tuple, which
ComposeUI passes to `content` as its arguments. To refuse the click, `prepare` raises a
`ValueError` or an `OSError`: an error notification then shows the error's text, and no file is
made. Set `enabled_if` to the condition that the button needs, such as a selected row:

```python
import composeui as cui


@cui.define_view
class HistoryView(cui.VerticalView):
    runs: cui.TableView = cui.child(cui.TableView, headers=["Run"], rows=[["run-1"], ["run-2"]])
    archive: cui.DownloadView = cui.child(cui.DownloadView, text="Download the run", in_job=True)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.archive.prepare = self.selected_run
        self.archive.content = self.run_archive
        self.archive.enabled_if = lambda: bool(self.runs.selected_rows)

    def selected_run(self) -> tuple[str]:
        if not self.runs.selected_rows:
            raise ValueError("Select a run")
        return (self.runs.rows[self.runs.selected_rows[0]][0],)

    def run_archive(self, run: str) -> cui.DownloadedFile:
        # in the job: it reads no view
        return cui.DownloadedFile(f"{run}.zip", run.encode(), "application/zip")
```

The button is then enabled only while the condition is true and no file is being made.
ComposeUI checks the condition again when a view field or a task's state that it reads changes. With
`enabled_if`, the button owns its `is_enabled`: the app doesn't set it.

It is a [button](basic-widgets.md#buttons) too: its `variant` is `SECONDARY` by default, and
`clicked` emits before the file is made. A study saves none of its own fields: the app's code sets
them.

To give a file without a button, call the main view's `download(filename, content, media_type)`,
for example from a job's `finished` callback, not from the job function. While no backend
shows the main view, as in a test, `main_view.downloads` keeps the files (see
[Test a download](../user-guide/testing.md#test-a-download)).

What each backend does with the file:

- **The web** downloads it in the browser: the page stays. The session keeps the file until the
  page fetches it, for 10 minutes at most, then 1 minute more. It keeps 16 files at most, and
  256 MiB of bytes. Past these limits, the oldest file goes. Only the page of the same session can
  fetch it.
- **Qt** shows its save dialog, with `filename` as the name. Qt asks before it replaces a file.
- **Textual** shows the save picker of `textual-fspicker`, with `filename` as the name. It
  replaces a file that exists without asking.

On Qt and Textual, a file that comes while a dialog is open waits for that dialog. The file is
written beside the target first, then replaces it, so a failed write leaves the target as it was.
The status bar says when the file is saved, and a notification why it can't be.

## Large files

`content` can return a file of any size in two ways: a `Path` of a file that the app writes in a
job, or a `StreamContent` that writes the file as the user receives it.

**A file written first.** Write the file in a job, and return its `Path`:

```python
import csv
import tempfile
from pathlib import Path

import composeui as cui

#: where the app writes its exports
EXPORTS = Path("exports")


@cui.define_view
class RunsView(cui.VerticalView):
    runs: cui.TableView = cui.child(cui.TableView, headers=["Run", "Result"])
    export: cui.DownloadView = cui.child(
        cui.DownloadView, text="Export CSV", filename="runs.csv", in_job=True
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.prepare = self.shown_runs
        self.export.content = self.runs_csv

    def shown_runs(self) -> tuple[list[str], list[list[str]]]:
        # at the click, on the main thread: a change sets new lists, so these stay as they are
        return (self.runs.headers, self.runs.rows)

    def runs_csv(self, headers: list[str], rows: list[list[str]]) -> Path:
        # in the job: it reads no view. A file of its own, as another session can export too
        EXPORTS.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", newline="", encoding="utf-8", suffix=".csv", dir=EXPORTS, delete=False
        ) as file:
            writer = csv.writer(file)
            writer.writerow(headers)
            writer.writerows(rows)
        return Path(file.name)
```

The job writes the file on the disk, in a thread of its own. Then the web sends the file from the
disk in pieces, and Qt and Textual copy it: it is never whole in memory. The user's download
starts once the file is written. The user gets it as `filename`, `runs.csv`. ComposeUI never
deletes the file: the app writes each export to a new file in a folder of its own, as another
session can export at the same time, and deletes the old files, for example by their age.

**A file written as it is sent.** For an export of many gigabytes, such as the rows of a large
Parquet dataset, writing the file first takes as much disk, and the user waits for the whole file.
Return a `StreamContent` instead. Its `write` function writes the file to the binary file that it
gets, in order:

```python
import csv
import io
from pathlib import Path
from typing import BinaryIO

import composeui as cui

#: a large file of measures: sensor, time, value
MEASURES = Path("measures.csv")


@cui.define_view
class MeasuresView(cui.VerticalView):
    sensor: cui.InputView = cui.child(cui.InputView, placeholder="Sensor")
    export: cui.DownloadView = cui.child(cui.DownloadView, text="Export CSV", filename="sensor.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.content = self.sensor_csv

    def sensor_csv(self) -> cui.StreamContent:
        sensor = self.sensor.text  # read at the click: `write` runs later

        def write(sink: BinaryIO) -> None:
            text = io.TextIOWrapper(sink, encoding="utf-8", newline="", write_through=True)
            writer = csv.writer(text)
            with MEASURES.open(newline="", encoding="utf-8") as measures:
                writer.writerows(row for row in csv.reader(measures) if row[0] == sensor)
            text.detach()  # the file stays open: ComposeUI closes it

        return cui.StreamContent(write)
```

`write` gets a file that accepts `write` and nothing that seeks. PyArrow's
`pyarrow.csv.CSVWriter` and `pyarrow.parquet.ParquetWriter` write to it, for example. Follow
these rules:

- **Read the views in `content`, not in `write`.** `content` runs at the click, in order with the
  user's other changes. `write` runs later, on a thread of its own, once the user saves the file,
  while the user goes on working. Give `write` only the values that it needs. It must not read or
  change a view or the model.
- **Keep the source as it is.** `write` reads the source while the file is sent: a source that
  changes meanwhile gives a file that holds parts of both.
- **Let the errors through.** When the user no longer wants the file, for example after a cancel
  of the browser's download, the next `write` to the file raises. `write` then stops. An error of
  `write` ends the file too.

What each backend does:

- **The web** runs `write` when the browser fetches the file, once: a second fetch of the same
  file fails. The browser receives the file as `write` writes it. When the browser reads slowly,
  `write` waits, so the server holds about 1 MiB of the file at most. An error before the first
  bytes gives a failed download. An error after them breaks the connection, and the browser shows
  a failed download, not a short file. The browser can't resume the download, and doesn't know the
  file's size. At most `WebSettings.max_download_streams` files (8 by default) are written at
  once on the server, and `max_session_download_streams` (2 by default) for one browser; the next
  wait for one to end. A session's end stops its files. A server
  that stops, or restarts with `--reload`, waits for the files being sent for
  `WebSettings.shutdown_timeout` seconds (5 by default), then stops them: the browser shows a
  failed download.

  The web sends the file in pieces of 256 KiB. A `write` that takes long to write one, for
  example one that filters most rows out, sends nothing meanwhile. A proxy in front of the app
  can then end the download at its read timeout, 60 seconds in nginx (`proxy_read_timeout`).
- **Qt and Textual** run `write` in a job, after the save dialog. The file is written beside the
  target, then replaces it. New, Open and closing the app cancel the job, and leave the target as
  it was.

A plain generator can't give a file in pieces. In Python, calling a generator runs none of its
code: its code runs only as its pieces are read, and it can read the views long after the click.
See [Downloads on the web](../technical-guide/web-file-transfers.md#downloads-on-the-web)
for the design.
