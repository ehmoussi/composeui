# Dashboards from a dataframe

This page turns a dataframe into a dashboard. It starts with a dashboard's main view and a
tutorial, then describes each helper of `composeui.core.dashboard`. The helpers take any frame that
[Narwhals](https://narwhals-dev.github.io/narwhals/) reads: pandas, Polars, PyArrow, or a lazy
Polars frame. They fill ordinary views, or give plain values. The views keep the state, as in any
other app.

ComposeUI does not install your frame library. The examples of this page use Polars, on the web:

```bash
pip install "composeui[web]" polars
```

## A dashboard's main view

`DashboardView`, from `composeui.core.dashboard`, is a `MainView` for a dashboard. Its
[width on the web](../widgets/organizing-the-window.md#page-width) is `WIDE`, and it has no File
menu:

```python
import composeui as cui


@cui.define_view
class SalesDashboard(cui.DashboardView):
    app_title = "Sales"

    status: cui.LabelView = cui.child(cui.LabelView)
    sales: cui.ChartView = cui.child(cui.ChartView, title="Sales by month")
```

A dashboard that saves [studies](core-concepts.md#studies) sets `has_file_menu = True` and its
`extension`. The [Uber pickups example](../../src/examples/uberpickups.py) does, so that a study
keeps the hour picked.

## A first dashboard

This dashboard shows the world's earthquakes of 2025, from a Parquet file of the U.S. Geological
Survey's catalogue. The user filters the earthquakes by magnitude, period, depth, and event type.
A row of metrics, a map, a histogram of the magnitudes, and a table show the earthquakes that the
filters keep, and the table exports them as CSV. The complete app is the
[world earthquakes example](../../src/examples/earthquakes/dashboard.py). The screenshots show
the complete app, which also has the median depth, a chart of the depth classes, a chart of the
events per day, and the 5,000 strongest on its map. Textual has no map.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The dashboard combines filters, metrics, a map, charts, and a table](../images/earthquakes_dashboard-web.png) | ![The dashboard combines filters, metrics, a map, charts, and a table, on Qt](../images/earthquakes_dashboard-qt.png) | ![The dashboard combines filters, metrics, charts, and a table, in a terminal](../images/earthquakes_dashboard-textual.png) |

### Read the data in a task

A task reads the file in a thread, so that the window shows while it reads. It returns a frame,
in your frame library. Here, Polars reads the file.
[`@shared_data`](shared-by-sessions.md#data-shared-by-the-sessions) reads it once for every
session, and gives each session its own clone of the frame. Data too large to keep in memory goes
in a [shared database](sqlite-model.md#filled-once-read-only) that SQLite queries instead:

```python
import polars as pl

import composeui as cui

DATA_URL = (
    "https://raw.githubusercontent.com/ehmoussi/composeui/main/"
    "src/examples/earthquakes/earthquakes-sample.parquet"
)


@cui.shared_data
def read_earthquakes(_job: cui.Job[pl.DataFrame]) -> pl.DataFrame:
    return pl.read_parquet(DATA_URL)
```

### Declare the filters

`column_filter` gives a view field a filter of one column of the frame. Its first argument is the
view class, its second the column's name. The other arguments go to the view class. Here, a
sidebar holds four filters:

```python
import composeui as cui


@cui.define_view
class Filters(cui.SidebarView):
    magnitude: cui.FormFloatRangeSliderView = cui.column_filter(
        cui.FormFloatRangeSliderView, "Magnitude", label="Magnitude"
    )
    period: cui.FormDateRangeInputView = cui.column_filter(
        cui.FormDateRangeInputView, "Time (UTC)", label="Period"
    )
    depth: cui.FormFloatRangeSliderView = cui.column_filter(
        cui.FormFloatRangeSliderView, "Depth (km)", label="Depth (km)"
    )
    event_types: cui.FormMultiComboBoxView[str] = cui.column_filter(
        cui.FormMultiComboBoxView[str], "Event type", label="Event types"
    )
```

[Filters of a frame's columns](#filters-of-a-frames-columns) lists the views that a filter can
be.

### Show the rows that the filters keep

The main view starts the task, and two [reactive methods](reactive-methods.md) read its result.
`fill_filters` gives each filter the values of its column. `filtered` gives the rows that every
filter keeps. Both find the filters in the view that they get and in its child views, at any
depth: here, the main view and its sidebar. Each method runs again when a field that it reads
changes, so the dashboard follows each change of a filter:

```python
import composeui as cui

#: bins of half a magnitude, from 2.5 to 9.5
EDGES = [edge / 2 for edge in range(5, 20)]


@cui.define_view
class Summary(cui.HorizontalView):
    events: cui.MetricView = cui.child(cui.MetricView, label="Events")
    strongest: cui.MetricView = cui.child(cui.MetricView, label="Strongest magnitude")


@cui.define_view
class EarthquakesDashboard(cui.DashboardView):
    app_title = "World earthquakes"

    filters: Filters = cui.child(Filters, title="Filters")
    status: cui.LabelView = cui.child(cui.LabelView)
    summary: Summary = cui.child(Summary)
    locations: cui.MapView = cui.child(
        cui.MapView,
        title="The 1,000 strongest",
        color_scale=cui.ColorScale.sequential(low=0, high=300),
        legend_title="Depth (km)",
    )
    magnitudes: cui.ChartView = cui.child(
        cui.ChartView, title="Magnitudes", x=cui.Axis("Magnitude"), y=cui.Axis("Events")
    )
    table: cui.SourceTableView = cui.child(cui.SourceTableView, export_filename="earthquakes.csv")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loader = self.jobs.task(read_earthquakes)
        self.loader.show_state(
            self.status, views=[self.summary, self.locations, self.magnitudes, self.table]
        )
        self.loader.start()

    @cui.reactive
    def fill(self) -> None:
        earthquakes = self.loader.result
        if earthquakes is not None:
            cui.fill_filters(self, earthquakes)

    @cui.reactive
    def show_earthquakes(self) -> None:
        earthquakes = self.loader.result
        if earthquakes is None:
            return
        rows: pl.DataFrame = cui.filtered(earthquakes, self)
        strongest = rows["Magnitude"].max()
        self.summary.events.value = f"{rows.height:,}"
        self.summary.strongest.value = "-" if strongest is None else f"{strongest:.1f}"
        self.locations.points = cui.points_of(
            rows.top_k(1000, by="Magnitude"), "Latitude", "Longitude", value="Depth (km)"
        )
        counts = cui.histogram(rows["Magnitude"], EDGES)
        self.magnitudes.series = [cui.Series.histogram("Events", EDGES, counts)]
        cui.show_frame(self.table, rows)


if __name__ == "__main__":
    cui.run(EarthquakesDashboard)
```

Put the three blocks in a file, such as `app.py`, and run it with `composeui run app.py`. Then open
http://127.0.0.1:8000 in a browser, or add `--backend qt` or `--backend textual`. Textual shows
no map.

Fill the filters from the whole frame, in a method of their own: filled from the rows filtered, a
filter would offer only the values that the other filters keep.

### Move a panel into its own view class

A filter is a field of a view, with its column, so it moves with its view class. A first
version of the dashboard can declare the four filters as fields of `EarthquakesDashboard` itself.
Moved into the `Filters` sidebar, they need no change to the methods: `fill_filters(self, ...)`
and `filtered(..., self)` find them in the sidebar, as they found them in the main view.

`fill_filters` and `filtered` read where the filters are without making it an input of the
reactive method. Only the filters' choices are its inputs: the method runs again when the user
changes a filter, and not when another view changes.

To let the user share a filtered dashboard on the web, name the filters and the table in
`address_views` (see
[Links that keep the state](../widgets/organizing-the-window.md#links-that-keep-the-state)). The
filters of a link wait for `fill_filters`.

## Filters of a frame's columns

`column_filter(cls, column, ...)` gives a view field a `cls` view that filters the rows by the
frame's `column`. `cls` is one of these views, or one of its form rows, such as
`FormMultiComboBoxView`:

| View | Column | What `fill_filters` sets |
| --- | --- | --- |
| `MultiComboBoxView[str]`, `CheckListView[str]` | texts, categories, whole numbers, booleans | `values`: the column's values, as texts, in order |
| `RangeSliderView` | whole numbers | `minimum`, `maximum`, and a `step` of at least 1 |
| `FloatRangeSliderView` | numbers | `minimum`, `maximum`, and a `step` of 1, 2, or 5 times a power of 10, for about a hundred steps |
| `DateRangeInputView` | dates, or dates and times | `minimum` and `maximum`: the first and the last day |

A choice takes the values as texts, so that a page posts a value by its text, never by its
position. It offers at most `MAX_CHOICES` (1000) values: a column with more raises a
`ValueError`. A range leaves out NaN and the infinities. `fill_filters` raises a `TypeError` for a
column of another kind, and a `ValueError` for a column that the frame doesn't have.

`filtered(frame, view)` keeps the rows that every filter accepts, and gives them in the frame's
own library, lazy if the frame was:

- **A choice** keeps the rows of its values. While nothing is chosen, it keeps no row.
- **A range** keeps the rows between its two ends, both included.
- **A date range** keeps the rows from its first day to its last day, the times of the last day
  included. A column with a time zone compares the days in its own time zone.
- **An untouched filter keeps every row.** A choice of all its values, and an end at its limit (a
  range's first or last step, an empty date), filter nothing: a row without a value stays too.

Filled again, for example with a newer file, a filter keeps what the user chose. A choice keeps
the values that are still there. A range keeps its ends, and an end at its limit moves to the new
limit.

## Counts for a bar chart

`counts_of(frame, column, categories)` counts the rows with each of `categories` in `column`. It
gives 0 for a category of no row, in the order of `categories`, so that each bar stays in place
while the rows change. The rows without a value are in no category. Give the counts to
`Series.bars`, and the categories' labels to the chart, for example with
[`bar_chart`](../widgets/charts.md#kinds-of-chart):

```python
import polars as pl

import composeui as cui

TYPES = ["earthquake", "explosion", "landslide"]


@cui.define_view
class EventTypes(cui.VerticalView):
    by_type: cui.ChartView = cui.bar_chart("Events by type", TYPES, y=cui.Axis("Events"))


view = EventTypes()
rows = pl.DataFrame({"Event type": ["earthquake", "landslide", "earthquake", None]})
counts = cui.counts_of(rows, "Event type", TYPES)  # [2, 0, 1]
view.by_type.series = [cui.Series.bars("Events", counts)]
```

The [world earthquakes example](../../src/examples/earthquakes/dashboard.py) counts its events by
depth class this way, after an expression of Polars puts each depth in its class.

## A frame in a table

`show_frame(table, frame)` shows the rows of `frame` in a [large table](../widgets/large-tables.md),
on a [`DataFrameSource`](../widgets/large-tables.md#rows-in-a-dataframe). The table keeps its sort
and its filters on the columns that the new frame still has. The table's filter bar offers every
column. With `filterable=False`, the table keeps its own `filterable_columns`. A lazy frame needs a
`DataFrameSource` with its `id_column`: set the table's `source` yourself, or collect the frame
first.

## A file from a user

`read_frame(path, backend=...)` reads a CSV or Parquet file that a user gave, for example the `path`
of an [uploaded file](../widgets/file-upload.md). `backend` is the library that reads it, such as
`"polars"` or `"pandas"`. It gives a Narwhals frame: `to_native()` gives the library's own.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A drop area, metrics, and the uploaded file's rows on tabs](../images/dataexplorer-web.png) | ![A drop area, metrics, and the uploaded file's rows on tabs, on Qt](../images/dataexplorer-qt.png) | ![A button that chooses a file, metrics, and the file's rows on tabs, in a terminal](../images/dataexplorer-textual.png) |

- **A file ending in `.parquet`** reads as Parquet. `read_frame` refuses a file that isn't Parquet,
  or whose description of its columns is damaged or larger than `MAX_PARQUET_METADATA_SIZE`
  (16 MiB).
- **Any other file** reads as CSV. Its separator is the most frequent of a comma, a semicolon, a
  tab, and a bar on its first line, outside quotes. `read_frame` refuses a compressed CSV file.
  It also refuses a file of more than `max_columns` columns (`MAX_COLUMNS`, 1000 by default), or
  whose first line is longer than 64 KiB: a library can take seconds to read a small file of
  many columns.

A refused file raises a `ValueError`, which a task shows as its error. Each session reads its
whole file into memory. A Parquet file's columns are compressed: it can take much more memory than
its size. Before you give such an app to the public, set
`WebSettings(max_upload_size=...)` for your server's memory, or read the file in a process with a
memory limit. The [data explorer example](../../src/examples/dataexplorer.py) reads a user's file
with it.

## Download a frame

`frame_content(frame)` gives the rows of `frame` as a file that a
[`DownloadView`](../widgets/download.md) gives: a CSV file, or a Parquet file with
`is_parquet=True`. The frame's library writes the file as the user receives it (see
[Large files](../widgets/download.md#large-files)). Set the button's `content` to a function that
gives it, where the rows are known, such as the reactive method that filters them:

```python
import polars as pl

import composeui as cui


@cui.define_view
class Export(cui.VerticalView):
    download_rows: cui.DownloadView = cui.child(
        cui.DownloadView, text="Download these rows", filename="rows.csv"
    )


view = Export()
rows = pl.DataFrame({"Magnitude": [5.4, 4.9], "Place": ["Alaska", "Taiwan"]})
view.download_rows.content = lambda: cui.frame_content(rows)
```

The file holds the rows as they are when `content` is set. Name the file with the button's
`filename`, such as `rows.csv`.

In a CSV file, a column name or a text that a spreadsheet would run as a formula gets a `'`, at
its start or after a `;` or a carriage return, as in a table's
[Export CSV](../widgets/large-tables.md#cells-selection-copy-and-export). Set
`escapes_formulas=False` to write the exact values.
