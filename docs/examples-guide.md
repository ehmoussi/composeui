# Examples guide

The example apps in [`src/examples/`](../src/examples/) show ComposeUI's features in
complete apps. This guide says what each example shows, and how to run it. Each section
has a screenshot of the example on each backend that shows it. The
[user guide](user-guide.md) and the pages of [Widgets](widgets.md) explain each feature. The
examples live in the repository.
The [earthquakes dashboard](#world-earthquakes), its [application](#earthquake-sequences), the
[data explorer](#data-explorer), the [earthquake analysis](#earthquake-analysis), the
[Kelmarsh dashboard](#kelmarsh-wind-farm), its
[study](#kelmarsh-wind-farm-study), [Vélib' live](#vélib-live), the
[heat sink study](#heat-sink-study), the [heat sink results](#heat-sink-results), and the
[widget gallery](#widget-gallery) also run as standalone scripts.

## Contents

- [Run an example](#run-an-example)
- [Overview](#overview)
- [Where to start](#where-to-start)
- [World earthquakes](#world-earthquakes)
- [Earthquake sequences](#earthquake-sequences)
- [Data explorer](#data-explorer)
- [Earthquake analysis](#earthquake-analysis)
- [Kelmarsh wind farm](#kelmarsh-wind-farm)
- [Kelmarsh wind farm study](#kelmarsh-wind-farm-study)
- [Vélib' live](#vélib-live)
- [Heat sink study](#heat-sink-study)
- [Heat sink solver](#heat-sink-solver)
- [Heat sink results](#heat-sink-results)
- [Widget gallery](#widget-gallery)
- [Pipe form](#pipe-form)
- [Markdown viewer](#markdown-viewer)
- [Study inputs](#study-inputs)
- [Task view](#task-view)
- [Pipe chart](#pipe-chart)
- [Pipe catalogue](#pipe-catalogue)
- [Pipe sweep](#pipe-sweep)
- [Large table](#large-table)
- [First dashboard](#first-dashboard)
- [Uber pickups](#uber-pickups)
- [Uber pickups on a dataframe](#uber-pickups-on-a-dataframe)
- [Figure viewer](#figure-viewer)
- [Batman](#batman)
- [Cantilever beam](#cantilever-beam)
- [Web hello](#web-hello)
- [Textual demo](#textual-demo)

## Run an example

Clone the repository, and install in it the extras of the backends that you want (see the
[README](../README.md#installation)). Then run an example as a module:

```bash
uv run python -m examples.pipeform --backend qt
```

`--backend` takes `qt`, `textual`, or `web`. Without `--backend`, the `COMPOSEUI_BACKEND`
environment variable picks the backend. Without both, each example starts its own default
backend, which the [overview](#overview) gives. `--help` lists the other
options, such as `--language` and `-f FILE`.

## Overview

| Example | Default backend | Shows |
| --- | --- | --- |
| [`earthquakes/dashboard.py`](../src/examples/earthquakes/dashboard.py) | web | The world's earthquakes of a year: dashboard filters, metrics, a map colored by depth, a histogram, a line chart, and a large table exported as CSV |
| [`earthquakes/application.py`](../src/examples/earthquakes/application.py) | web | The earthquakes dashboard grown into an application: pages, the aftershock sequences of a catalogue of a million events, a tree beside a record table with a menu and details on each row, a form dialog, a confirm dialog, a SQLite study, a notification, a French translation |
| [`dataexplorer.py`](../src/examples/dataexplorer.py) | web | A profile of a CSV or Parquet file, or of the earthquake catalogue: a drop area, a reusable task, a summary of each column, a histogram, a heatmap of correlations, a large table colored by a scale and exported, pandas or Polars through Narwhals |
| [`earthquakes/analysis_app.py`](../src/examples/earthquakes/analysis_app.py) | web | A notebook's functions given an app: a module without ComposeUI, called in a task that keeps the latest choice only, a Matplotlib figure as an image, a click on a log chart, a Markdown report downloaded with its figures |
| [`kelmarsh.py`](../src/examples/kelmarsh.py) | web | Wind and power measurements, dashboard filters, metrics, three charts, a turbine map, a table, and a CSV download |
| [`kelmarsh_study.py`](../src/examples/kelmarsh_study.py) | web | Dashboard pages, anomaly review, a record table with details and actions, a form dialog, SQLite studies, and a French translation |
| [`velib.py`](../src/examples/velib.py) | web | Paris's bike-sharing stations live: a service that reads a feed for every session, a repeating task, metrics and their trend, a map and a chart updated at each reading, alarms in a table with cell states and a button, a history the app keeps |
| [`heatsink/study.py`](../src/examples/heatsink/study.py) | web | A design study of a heat sink: a checked form and its drawing, a sweep, a grid, or a Monte-Carlo draw set in a table, a job stopped and continued, points in a SQLite study, curves with a limit, a heatmap, a histogram, a report with its figure |
| [`heatsink/monitor.py`](../src/examples/heatsink/monitor.py) | textual | An external solver followed from a terminal: its input file written from a form, a table of the case's files, its output in a console, its residuals on a log scale as they come, a clean stop, an option of the app's own |
| [`heatsink/results.py`](../src/examples/heatsink/results.py) | qt | The results of a computation in 3D: VTU files read with VTK, a mesh colored by its groups or by a field with its legend, a group among the other cells, a deformation, preset views, an image, and a curve along a fin's height |
| [`gallery.py`](../src/examples/gallery.py) | web | Every public view, a page per family, each above the code that makes it: series colors, fills, steps, dots and gaps; header groups, row headers, a cell over two rows and a link in a table; a reload button; a question before a file is replaced; the window's menus, toolbar, ribbon and status zones |
| [`pipeform.py`](../src/examples/pipeform.py) | web | Forms and their checks, pages, a menu, a confirm dialog, Markdown help, a French translation |
| [`markdownviewer.py`](../src/examples/markdownviewer.py) | web | A Markdown view, a file path input, a notification, an option of the app's own, no File menu |
| [`studyinputs.py`](../src/examples/studyinputs.py) | web | A table of a study's files: paths picked by each row's kind, relative to the study's folder; a summary saved after asking before replacing a file |
| [`taskview.py`](../src/examples/taskview.py) | web | Jobs in threads, metrics, a progress bar, a step chart, an expander, a button and a link in a table's cells, a French translation |
| [`pipechart.py`](../src/examples/pipechart.py) | qt | Line and scatter charts, a reference line, tabs, a table, check boxes and comboboxes in a table's cells, colored, marked, and disabled cells, cells spanning rows, a header group, row headers |
| [`pipecatalogue.py`](../src/examples/pipecatalogue.py) | web | A SQLite model, a sidebar, a list of views, a tree, resizable panes, a form dialog, a date input |
| [`pipesweep.py`](../src/examples/pipesweep.py) | web | A job writing to a SQLite model, a progress bar, a line chart and a table on tabs, a French translation |
| [`largetable.py`](../src/examples/largetable.py) | qt | A large table of a million rows in SQLite, read as they show, sorted by a click on a header, searched and filtered in its bar, exported as CSV |
| [`uberdashboard.py`](../src/examples/uberdashboard.py) | web | A first dashboard from a CSV: filters of a frame's columns in a sidebar, a multi-combobox, a date range, a range slider, metrics, a bar chart, a map, a large table, and a download of the rows shown |
| [`uberpickups.py`](../src/examples/uberpickups.py) | web | A CSV URL loaded once into a SQLite database that the sessions share, reactive methods, a slider in a sidebar that filters a large table and a street map and marks a bar chart |
| [`uberpickupsframe.py`](../src/examples/uberpickupsframe.py) | web | The Uber pickups app on a Polars frame instead of SQLite: a large table of a dataframe |
| [`figureviewer.py`](../src/examples/figureviewer.py) | web | An image from a file, and a Matplotlib figure that a slider redraws in a task |
| [`batman.py`](../src/examples/batman.py) | qt | Series colors, fills, and clicks on a chart |
| [`beam.py`](../src/examples/beam.py) | qt | A 3D mesh in VTK or vtk.js: its groups in color, the other cells transparent, its edges, a new mesh, its fields with a legend, its deformation, and the user's camera |
| [`webhello.py`](../src/examples/webhello.py) | web only | A form on the web backend, built with `WebApplication` |
| [`textual_demo.py`](../src/examples/textual_demo.py) | textual | A small form in a terminal |

The tests in [`tests/`](../tests/) also run these examples, as
[Testing your app](user-guide/testing.md) shows. When you change an example, run its tests.

## Where to start

Start with [World earthquakes](#world-earthquakes) to see how to turn a dataframe into a
dashboard. [Earthquake sequences](#earthquake-sequences) grows it into an application, with
pages and a review that a study saves. The [Kelmarsh wind farm](#kelmarsh-wind-farm) is another
dashboard, and the
[Kelmarsh wind farm study](#kelmarsh-wind-farm-study) adds pages to it and saves the user's work.

Read the examples in this order. Each one adds a few features to the ones before it:

1. [Pipe form](#pipe-form): forms and their checks, pages, menus, and a translation. It
   follows [Building views](user-guide/building-views.md) and [Forms](user-guide/forms.md) of the
   user guide.
2. [Markdown viewer](#markdown-viewer): a small app without studies, with a command-line
   option of its own.
3. [Task view](#task-view): jobs in threads, with their progress.
4. [Pipe chart](#pipe-chart): charts, tabs, and the widgets in the cells of a table.
5. [Pipe catalogue](#pipe-catalogue): a SQLite model, with the views that follow it.
6. [Pipe sweep](#pipe-sweep): a job that writes to a SQLite model.

The other examples each show one topic:

- [Study inputs](#study-inputs): a table of a study's files, with a path widget for each row's
  kind.
- [Large table](#large-table): a million rows of SQLite in a large table.
- [First dashboard](#first-dashboard): a dashboard from a CSV file, with filters, metrics,
  a chart, a map, a table, and a download. It follows
  [Dashboards from a dataframe](user-guide/dashboards.md) of the user guide.
- [Uber pickups](#uber-pickups): a CSV download in a loading task, a bar chart, and a map.
- [Uber pickups on a dataframe](#uber-pickups-on-a-dataframe): the same app on a
  dataframe, in a large table.
- [Data explorer](#data-explorer): a profile of a user's own file, with a summary of each
  column, a histogram, correlations, and its rows filtered and exported.
- [Earthquake analysis](#earthquake-analysis): an app around the functions and the Matplotlib
  figures that you already have, with a click on a chart and a report.
- [Figure viewer](#figure-viewer): an analysis's own Matplotlib figure, redrawn by a slider.
- [Batman](#batman): the look of a chart, and clicks on it.
- [Cantilever beam](#cantilever-beam): a 3D mesh, its groups, its fields, its deformation, and
  its camera.
- [Web hello](#web-hello): an app that only the web shows.
- [Textual demo](#textual-demo): an app in a terminal.
- [Vélib' live](#vélib-live): a service that the sessions share, a repeating task, and alarms
  that the user acknowledges.
- [Heat sink study](#heat-sink-study): a design study with your own model, whose points a job
  computes, stops, and continues.
- [Heat sink solver](#heat-sink-solver): an existing program that the app runs, follows, and stops,
  in a terminal.
- [Heat sink results](#heat-sink-results): the temperature and the deformation of a part in 3D, read
  from result files.
- [Widget gallery](#widget-gallery): every public view, with the code that makes it.

## World earthquakes

[`earthquakes/dashboard.py`](../src/examples/earthquakes/dashboard.py) shows the earthquakes of
magnitude 2.5 or more recorded worldwide in 2025. Select a magnitude range, a period, a depth
range, and the event types in the sidebar. The script has 185 lines.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.earthquakes.dashboard
uv run --extra pyside6 python -m examples.earthquakes.dashboard --backend qt
uv run --extra tui python -m examples.earthquakes.dashboard --backend textual
```

From a copy of the `earthquakes` folder, run one of these commands in it. uv installs the
dependencies declared in the script, and the ComposeUI revision that its metadata names.

```bash
uv run dashboard.py
uv run --with "composeui[pyside6]" dashboard.py --backend qt
uv run --with "composeui[tui]" dashboard.py --backend textual
```

The [sample](../src/examples/earthquakes/earthquakes-sample.parquet) has 29,339 events from the
catalogue of the U.S. Geological Survey (USGS). Most are earthquakes. The others are mining
explosions, explosions, landslides, other events, and a volcanic eruption. Keep it beside the
script, so that the script doesn't download it. If the sample is absent, the script
reads it from the repository on GitHub.
[`scripts/earthquakes_sample.py`](../scripts/earthquakes_sample.py) wrote it from the
[USGS earthquake catalogue](https://earthquake.usgs.gov/fdsnws/event/1/). USGS data is in the
public domain.

The metrics show the number of events, the strongest magnitude, and the median depth. The map
shows the 5,000 strongest events of the selection at most. So each change of a filter sends the
map a limited number of points. The map colors each event by its depth, from 0 to 300 km, and a
deeper event has the color of 300 km. A stronger event is a larger point. The pointer over an
event shows its magnitude, depth, and place. The histogram counts the magnitudes in bins of 0.5.
A line chart counts the events of each day.

The table holds the rows that match the sidebar filters. It shows each time to the second, and
each number with a fixed count of decimals. A click on a column's header sorts the rows, and a
change of a filter keeps the order. Its search and filter bar narrows them, and **Export CSV**
writes the rows that it shows, each value in full.

Textual shows the dashboard without the map. On the web and Qt, the map's street tiles use an
internet connection.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Earthquakes on the web](images/earthquakes_dashboard-web.png) | ![Earthquakes on Qt](images/earthquakes_dashboard-qt.png) | ![Earthquakes on Textual](images/earthquakes_dashboard-textual.png) |

It shows [filters of a frame's columns](user-guide/dashboards.md#filters-of-a-frames-columns),
[data shared by the sessions](user-guide/threads.md#data-shared-by-the-sessions),
[a frame in a table](user-guide/dashboards.md#a-frame-in-a-table) and its
[Export CSV](widgets/large-tables.md#cells-selection-copy-and-export),
[a map](widgets/maps.md) of
[points that carry data](widgets/maps.md#points-that-carry-data), a
[histogram](widgets/charts.md#histograms), and a
[line chart on dates](widgets/charts.md#dates-and-times).

## Earthquake sequences

[`earthquakes/application.py`](../src/examples/earthquakes/application.py) grows the
[earthquakes dashboard](#world-earthquakes) into an application, to review the aftershock
sequences of the world's great earthquakes since 1970. The script has 491 lines, beside the
185 lines of the dashboard that it imports.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.earthquakes.application
uv run --extra pyside6 python -m examples.earthquakes.application --backend qt
uv run --extra tui python -m examples.earthquakes.application --backend textual
```

From a copy of the `earthquakes` folder, run one of these commands in it. Keep
`dashboard.py` beside `application.py`, and `locales/fr.json` for French.

```bash
uv run application.py --language fr
uv run --with "composeui[pyside6]" application.py --backend qt
uv run --with "composeui[tui]" application.py --backend textual
```

The first start downloads the USGS catalogue, 1,048,030 events from 1970 to November 2026
(21 MB), beside the script. The next starts read that file.
[`scripts/earthquakes_sample.py`](../scripts/earthquakes_sample.py) wrote it with `--full`, and
a release of the repository publishes it. The tests and the screenshots read the
[sample](../src/examples/earthquakes/earthquakes-sample.parquet) of 2025 in its place.

A sequence starts at an earthquake of magnitude 7 or more. Its aftershocks are the earthquakes
of the next 30 days within a distance that grows with the magnitude: 71 km for a magnitude of 7,
94 km for 8 (Gardner and Knopoff, 1974). The app reads the catalogue and finds the sequences
once, for every session: 786 sequences in less than a second.

- **Overview** is the dashboard's page: the same filters, metrics, map, charts, and table, the
  latest earthquakes first. The filters apply to the other pages too: a sequence shows when its
  great earthquake passes them.
- **Sequences** shows a tree of the regions and their sequences beside the table of the
  sequences, in resizable panes. Select a region to show its sequences alone. Expand a row to
  see the count of its aftershocks, their distance, the largest one, and the comment.
  Open the row's menu to annotate or delete it. On Qt, right-click the row. On Textual, select
  it and press **Shift+F10**. On the web, use the button at the end of the row. An annotation
  records a region, a mechanism, and a comment. The region is required, and moves the
  sequence in the tree.
- **Report** counts the sequences to review, annotated, and deleted, for the filters.

**File** saves the filters and the SQLite annotations in one `.earthquakes` file. **New** and
**Open** ask before they discard unsaved changes. Qt and Textual also save a recovery copy of
unsaved work. Textual shows the overview without the map.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Earthquake sequences on the web](images/earthquakes_application-web.png) | ![Earthquake sequences on Qt](images/earthquakes_application-qt.png) | ![Earthquake sequences on Textual](images/earthquakes_application-textual.png) |

The dashboard grows into the application in these steps:

1. Make the dashboard's code reusable: its panels are already view classes, and
   `show_earthquakes` fills them from the rows filtered. Import them, and put them on a
   [page](widgets/organizing-the-window.md#pages), with the filters in the sidebar under the
   [side list of pages](widgets/organizing-the-window.md#pages-in-a-side-list).
2. Find the sequences once, in
   [data shared by the sessions](user-guide/threads.md#data-shared-by-the-sessions). Show them in
   a record table with [row details](widgets/table-rows.md#details-under-a-row) and a
   [row menu](widgets/table-rows.md#a-menu-on-each-row), beside a
   [tree](widgets/basic-widgets.md#tree) in
   [resizable panes](widgets/organizing-the-window.md#resizable-panes).
3. Check the annotation in a [form dialog](widgets/organizing-the-window.md#form-dialogs),
   and ask before a deletion in a [confirm dialog](widgets/organizing-the-window.md#dialogs).
   Keep the annotations in a per-session [SQLite model](user-guide/sqlite-model.md), whose change
   signal updates the pages, and save them with the filters in
   [study files](user-guide/saving-and-loading-state.md).
4. Show the sequences left to review in the
   [badge](widgets/organizing-the-window.md#a-badge-on-a-pages-entry) of the Sequences page,
   and [translate](user-guide/translation.md) the app into French. A
   [notification](user-guide/main-view.md#notifications) confirms each annotation.

The [application's tests](../tests/test_earthquakes_application.py) find the sequences of a
small catalogue, review a sample's sequences, and open the saved study again, without a
browser.

## Data explorer

[`dataexplorer.py`](../src/examples/dataexplorer.py) profiles a CSV or Parquet file that the user
drops or chooses, or the USGS catalogue of [Earthquake sequences](#earthquake-sequences). The
script has 266 lines.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.dataexplorer
uv run --extra pyside6 python -m examples.dataexplorer --backend qt
uv run --extra tui python -m examples.dataexplorer --backend textual
```

From a copy of the script, run one of these commands beside it. Add `--local` on the web when you
run the app on your own computer: it then takes files of any size (see
[Open folders, files and pages](user-guide/users-computer-and-browser.md#open-folders-files-and-pages-for-the-user)).

```bash
uv run dataexplorer.py
uv run --with "composeui[pyside6]" dataexplorer.py --backend qt
uv run --with "composeui[tui]" dataexplorer.py --backend textual
```

Polars reads the files. With `--engine pandas`, pandas reads them instead:
`uv run --with pandas --with pyarrow dataexplorer.py --engine pandas`. The script calls
[Narwhals](https://narwhals-dev.github.io/narwhals/), which runs the same code on both.
[`read_frame`](user-guide/dashboards.md#a-file-from-a-user) finds a CSV file's separator (a comma,
a semicolon, a tab, or a bar) from the file's first line. It refuses a compressed CSV file, and one
of more than 1000 columns.

**Open the earthquake catalogue** downloads the catalogue of a million events beside the script
the first time (21 MB), then opens it. The screenshots show the
[sample](../src/examples/earthquakes/earthquakes-sample.parquet) of
[World earthquakes](#world-earthquakes).

Above the tabs, the metrics show the file's rows, columns, and size. The tabs show:

- **Rows:** the file's rows in a large table. A numeric column's cells take their color from
  their value, from its lowest to its highest. The user sorts, searches, and filters the rows, and
  exports those shown as CSV.
- **Summary:** a row for each column, with its type, its missing values, and its lowest,
  highest, and mean numbers. A NaN or an infinite number counts as missing.
- **Histogram:** the numbers of the numeric column chosen, in 25 bins from its lowest to its
  highest.
- **Correlations:** the Pearson correlation of each pair of numeric columns, on the rows where
  both have a number, for the first 20 numeric columns.

Each session reads its whole file into memory: the catalogue takes about 86 MB with Polars. On the
web, the app refuses a file of more than 50 MiB (`max_upload_size`), unless it runs with `--local`.
A Parquet file is compressed, so it can take much more memory than its size. Before you give this
app to the public, set `max_upload_size` for your server's memory, or read the file in a process
with a memory limit.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Data explorer on the web](images/dataexplorer-web.png) | ![Data explorer on Qt](images/dataexplorer-qt.png) | ![Data explorer on Textual](images/dataexplorer-textual.png) |

It shows a [drop area](widgets/file-upload.md), a
[reusable task](user-guide/threads.md#reusable-loading-tasks) that a new file replaces,
[metrics](widgets/showing-results.md#metric), [tabs](widgets/organizing-the-window.md#tabs),
[a frame in a table](user-guide/dashboards.md#a-frame-in-a-table) with its
[colored columns](widgets/color-scales.md#colored-columns) and
[Export CSV](widgets/large-tables.md#cells-selection-copy-and-export), a
[histogram](widgets/charts.md#histograms), a [heatmap](widgets/charts.md#heatmaps), and
[an option of its own](user-guide/main-view.md#command-line-options-of-your-own).

The [explorer's tests](../tests/test_dataexplorer.py) read a file with a missing value and a NaN
with Polars and with pandas, open the catalogue, and export the rows shown, without a browser.

## Earthquake analysis

[`earthquakes/analysis_app.py`](../src/examples/earthquakes/analysis_app.py) gives an app to an
analysis written in a notebook. The analysis is in a file of its own,
[`earthquakes/analysis.py`](../src/examples/earthquakes/analysis.py). Its functions take a
dataframe and parameters. They return a number, a fit, a dataframe, or a Matplotlib figure. The
file imports nothing from ComposeUI, and the app calls its functions as they are. The app has
247 lines, and the analysis 90.

From the repository root, select the extra for the backend you want to run. The `report` extra
installs Matplotlib, for the figures of the analysis.

```bash
uv run --extra web --extra report python -m examples.earthquakes.analysis_app
uv run --extra pyside6 --extra report python -m examples.earthquakes.analysis_app --backend qt
uv run --extra tui --extra report python -m examples.earthquakes.analysis_app --backend textual
```

For standalone use, put `analysis_app.py` beside `analysis.py`. uv installs the packages of the
script's metadata:

```bash
uv run analysis_app.py
```

The app reads the USGS catalogue of [Earthquake sequences](#earthquake-sequences), a million
events since 1970. That example downloads the file beside the scripts, and this one reads it
there. Without the file, the app reads the catalogue from the web at each start (21 MB).

Small earthquakes are more frequent than large ones: about 10 times more for each unit of magnitude
less. This is the Gutenberg-Richter law, and the b-value is its slope, near 1. The law holds only
above the magnitude of completeness, from which the catalogue misses no earthquake.

- **Select a region or a period.** The app estimates the magnitude of completeness, then the
  b-value. For California, it finds 2.8, and a b-value of 1.00.
- **Click on the chart** where the counts start to follow a line, or move the slider. For the
  world, the estimate is wrong. The catalogue has the small earthquakes of the United States, and
  not those of most other regions. So the app finds 2.8, and a b-value of 0.33. Click at 5.0, and
  the b-value is 1.07. Textual has no click on a chart: use the slider.
- **Read the figure under the chart** to check your choice. It shows the b-value for each magnitude
  of completeness. The right one is where the b-value stops growing: about 4.5 to 5.0 for the
  world.
- **Download the report** in the "Report" tab: a zip file with the numbers in Markdown, and the
  two figures of the analysis.

The magnitude of completeness is the most frequent magnitude plus 0.2 (Woessner and Wiemer, 2005).
The b-value is the maximum-likelihood estimate for magnitudes in steps (Tinti and Mulargia, 1987),
with the error of Shi and Bolt (1982).

| Web | Qt | Textual |
| --- | --- | --- |
| ![The earthquake analysis on the web](images/earthquakes_analysis_app-web.png) | ![The earthquake analysis on Qt](images/earthquakes_analysis_app-qt.png) | ![The earthquake analysis on Textual](images/earthquakes_analysis_app-textual.png) |

To give your own notebook an app in the same way:

1. Move its functions to a module. Each one takes what it needs as arguments, and returns its
   result.
2. Make each figure with `matplotlib.figure.Figure`, not with `pyplot`, which keeps global state
   and isn't made for threads. This is often the only change.
3. Call the functions in a [task](user-guide/threads.md#reusable-loading-tasks), so that the app
   stays responsive. Start it with
   [`start_latest`](user-guide/threads.md#run-the-latest-call-only): when the user moves the
   slider, only the last value shows. Read the data once for every session with
   [`shared_data`](user-guide/threads.md#data-shared-by-the-sessions).
4. Show a figure in an [image](widgets/showing-results.md#image). Textual shows an image's
   description, unless the terminal can draw it. An image takes no click. When a figure needs one,
   draw its data in a [chart](widgets/charts.md). Here, the chart has a
   [log axis](widgets/charts.md#axes), a [reference line](widgets/charts.md#reference-lines), and
   [clicks](widgets/charts.md#clicks-on-a-chart).
5. Write the results in a [Markdown view](widgets/showing-results.md#markdown), and put them with
   the figures in a [download](widgets/download.md).

The [analysis tests](../tests/test_earthquakes_analysis.py) find a known b-value again, then click
on the chart, change the region, and open the report, without a window.

## Kelmarsh wind farm

[`kelmarsh.py`](../src/examples/kelmarsh.py) shows wind speed, power, and system availability at
the six Kelmarsh turbines. Select turbines, dates, and a wind speed range in the sidebar.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.kelmarsh
uv run --extra pyside6 python -m examples.kelmarsh --backend qt
uv run --extra tui python -m examples.kelmarsh --backend textual
```

From a directory with a copy of the script, run one of these commands. uv installs the
dependencies declared in the script. The script includes data loading, archive extraction,
and caching.

```bash
uv run kelmarsh.py
uv run --with "composeui[pyside6]" kelmarsh.py --backend qt
uv run --with "composeui[tui]" kelmarsh.py --backend textual
```

The [sample CSV](../src/examples/kelmarsh-sample.csv.gz) has 12,096 ten-minute records from
1 to 14 November 2016. Keep it beside the script to run offline after uv installs the
dependencies. If the sample is absent, the script downloads the 2016 archive and extracts the
same dates. Add `--full` to download all seven annual SCADA archives from 2016 to 2022
(about 2.3 GB in total). The script keeps the columns it uses in Parquet files under
`~/.cache/composeui/kelmarsh-8252025/`.

The dashboard measures energy from positive power readings at ten-minute intervals.
Capacity factor compares this production with the rated power of 2,050 kW per turbine over
the intervals with a power reading. System availability is the mean of the reported system
availability. The scatter chart shows up to 3,000 measurements. The table and download include
all rows that match the sidebar filters. Textual shows the dashboard without the map.
On the web and Qt, the map's street tiles use an internet connection.

The sample keeps the timestamps and three SCADA measurements. It adds the turbine name from
each filename and leaves invalid values blank. The rated power and turbine positions come
from the static data. Cubico Sustainable
Investments Ltd published the [Kelmarsh wind farm data](https://doi.org/10.5281/zenodo.8252025)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

| Web | Qt | Textual |
| --- | --- | --- |
| ![Kelmarsh on the web](images/kelmarsh-web.png) | ![Kelmarsh on Qt](images/kelmarsh-qt.png) | ![Kelmarsh on Textual](images/kelmarsh-textual.png) |

It shows [dashboard filters and exports](user-guide/dashboards.md), a
[large table](widgets/large-tables.md), and [charts](widgets/charts.md).

## Kelmarsh wind farm study

[`kelmarsh_study.py`](../src/examples/kelmarsh_study.py) extends the Kelmarsh dashboard with
anomaly review. Open **Anomalies** and expand a row to see its measurements. Open the row's
menu to annotate or dismiss it. On Qt, right-click the row. On Textual, select it and press
**Shift+F10**. On the web, use the button at the end of the row. An annotation records a cause,
a severity, and an optional comment. **Report** counts the periods to review, annotated periods,
and dismissed periods for the current filters.

```bash
uv run --extra web python -m examples.kelmarsh_study
uv run --extra pyside6 python -m examples.kelmarsh_study --backend qt
uv run --extra tui python -m examples.kelmarsh_study --backend textual
```

For standalone use, put `kelmarsh_study.py` beside `kelmarsh.py` and the sample CSV.
Keep `locales/kelmarsh_study/fr.json` in the same relative location for French. uv installs
the ComposeUI revision in the script's metadata.

```bash
uv run kelmarsh_study.py --language fr
```

The study starts with the same offline sample as the dashboard. Add `--full` to start with the
2016 to 2022 archives. The study remembers which data to load when you reopen it.
For each turbine and 1 m/s wind speed band, the app takes the median power from readings
with at least 95% availability. It uses reference values of at least 100 kW. An anomaly
starts when at least three consecutive ten-minute readings fall below 60% of their reference
power. Filters match an anomaly by turbine, start date, and mean wind speed.

**File** saves the filters and the SQLite annotations in one `.kelmarsh` file. **New** and
**Open** ask before they discard unsaved changes. Qt and Textual also save a recovery copy
of unsaved work. The web opens and saves studies through the browser. Textual places the
expanded details below the table and shows the overview without a map.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Anomalies on the web](images/kelmarsh_study-web.png) | ![Anomalies on Qt](images/kelmarsh_study-qt.png) | ![Anomalies on Textual](images/kelmarsh_study-textual.png) |

1. Reuse the dashboard's loader, filters, and chart updates. Put the metrics and overview
   charts on one [page](widgets/organizing-the-window.md#pages), and the power curve and
   measurements on another. Keep the filters in the sidebar for both pages, under the
   [side list of pages](widgets/organizing-the-window.md#pages-in-a-side-list), grouped in
   two sections.
2. Find periods in a loading job. Show them in a record table with
   [row details](widgets/table-rows.md#details-under-a-row) and a
   [row menu](widgets/table-rows.md#a-menu-on-each-row). Use a
   [form dialog](widgets/organizing-the-window.md#form-dialogs) to check annotation input.
3. Use a per-session SQLite model for annotations. Let the model's change signal update the
   review list and report. Use [study files](user-guide/saving-and-loading-state.md)
   to save and open the model and filters together.
4. Show the number of periods left to review in the
   [badge](widgets/organizing-the-window.md#a-badge-on-a-pages-entry) of the Anomalies page.

The [study tests](../tests/test_kelmarsh_study.py) drive the views and reopen a saved study
without a browser.

## Vélib' live

[`velib.py`](../src/examples/velib.py) follows the Vélib' bike-sharing stations of Paris as
their state changes. It reads the open data feed of Vélib' Métropole every minute, and shows
the bikes available and the empty and full stations.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.velib
uv run --extra pyside6 python -m examples.velib --backend qt
uv run --extra tui python -m examples.velib --backend textual
```

From a directory with a copy of the script, run one of these commands. uv installs the
dependencies declared in the script, and the ComposeUI revision that its metadata names. The
script has 556 lines.

```bash
uv run velib.py
uv run --with "composeui[pyside6]" velib.py --backend qt
uv run --with "composeui[tui]" velib.py --backend textual
```

The app needs an internet connection: it reads the feed, and has no recorded data to run
without it. It shows the time of Paris, which needs the time zones of the `tzdata` package on
Windows. uv installs it; without uv, run `pip install tzdata`. To serve the app on the web
alone, for example behind a reverse proxy, run this command:

```bash
uv run --extra web uvicorn examples.velib:create_app --factory
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Vélib' live on the web](images/velib-web.png) | ![Vélib' live on Qt](images/velib-qt.png) | ![Vélib' live on Textual](images/velib-textual.png) |

It shows:

- a [service](user-guide/threads.md#services-of-the-app) that reads the feed for every
  session, with a [repeating task](user-guide/threads.md#repeat-a-task). Each session asks the
  service for the last reading every 15 seconds. The session changes its views only when the
  reading, the alarms or a read error change.
- [metrics](widgets/showing-results.md#metric) with their change since the previous reading.
  Fewer empty or full stations is better: their rise shows red.
- a [map](widgets/maps.md) of the stations in alarm, drawn again at each reading, beside a
  chart of the bikes available. Textual has no map: it leaves it out.
- two [tabs](widgets/organizing-the-window.md#tabs). The "Alarms" tab shows in its badge
  the number of alarms that wait for the user.
- a table of alarms whose state shows in a badge
  ([How cells and headers look](widgets/tables.md#how-cells-and-headers-look)). An alarm
  is a warning, then critical after 15 minutes. A warning ends when its station is back, and
  its "Acknowledge" button is disabled. A critical alarm stays, even once its station is back,
  until the user acknowledges it with the button of its row
  ([Widgets in cells](widgets/table-cells.md#widgets-in-cells)). When its station alarms again
  before that, the new alarm is critical at once. The sessions share the alarms: an alarm
  acknowledged in a session shows so in the others. A station closed for works raises no alarm.
- a [large table](widgets/large-tables.md) of every station with its mechanical
  bikes, e-bikes and free docks. The stations selected in it show over time in a
  [chart](widgets/charts.md#dates-and-times).
- a [most height](widgets/tables.md#a-table-of-records) on both tables: their rows scroll
  inside them, not the page.
- a history that the app keeps in memory: the last 1,440 readings, a day or two. It starts
  empty at each start of the app, as the feed has no history.
- a `create_app` function for a server, beside `run` for the three backends.

The web draws the map, the table and the charts again at each reading, in about 0.2 to 0.4
seconds in a browser without a GPU. Empty and full stations are dots of the same color: the
map doesn't show which is which.

Vélib' Métropole publishes the
[feed](https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole) under
the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). The tests
and the screenshots use a [recording of the feed](../src/examples/velib-sample.json.gz), which
stays under the ODbL ([notice](../src/examples/velib-sample-NOTICE.md)).

## Heat sink study

[`heatsink/study.py`](../src/examples/heatsink/study.py) finds the heat sink that keeps an
electronic component under 90 °C. Its model is in a file of its own,
[`heatsink/thermal.py`](../src/examples/heatsink/thermal.py): the heat equation in the section of
a finned plate, solved with NumPy only. The model imports nothing from ComposeUI, so you can put
your own in its place.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.heatsink.study
uv run --extra pyside6 python -m examples.heatsink.study --backend qt
uv run --extra tui python -m examples.heatsink.study --backend textual
```

The figure of the report needs the `report` extra: add `--extra report` to the command.
For standalone use, put `study.py` beside `thermal.py`. uv installs the packages of the script's
metadata, with the `report` extra:

```bash
uv run study.py
```

In the "Heat sink" tab, describe the heat sink in the form: a drawing of its section follows your
changes. In the "Study" tab, select the kind of study, and check in the table the inputs that
vary. With "Sweep or grid":

- **One input** is a sweep, such as 4 to 40 fins. The chart shows the highest temperature with the
  90 °C limit. Few fins have too little surface, and many leave narrow gaps, whose air takes less
  heat: the best number is between them.
- **Two inputs** are a grid. The chart shows a curve for each value of the input that has fewer
  values, and a heatmap shows the whole grid.

"Monte-Carlo" draws the inputs that you check, each with its law. The app shows the histogram of
the temperatures, and the probability of exceeding the limit as the draws come.

**Run** starts a new study in place of the one shown. **Stop** keeps the points computed,
and **Continue** computes the others. A point that the model refuses, such as fins that don't fit on
the base, is marked as failed, and the study goes on. **File** saves the form, the table, and the
points in one `.heatsink` file. Continue also works in a study that you open again. **Reset inputs**
sets the first values of both tabs and keeps the results.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The heat sink study on the web](images/heatsink_study-web.png) | ![The heat sink study on Qt](images/heatsink_study-qt.png) | ![The heat sink study on Textual](images/heatsink_study-textual.png) |

1. Check the form's rows together with
   [`add_validator`](user-guide/forms.md#check-a-form): the fins must fit on the base. The
   app refuses to start a study with `refusing`, which shows the reason in a
   [notification](user-guide/main-view.md#notifications).
2. Draw the section with a [drawing](widgets/showing-results.md#drawing), which a
   [reactive method](user-guide/reactive-methods.md) makes again when the form changes.
3. Set what varies in a record table, with
   [check boxes and comboboxes in its cells](widgets/table-cells.md#widgets-in-cells). Another
   reactive method changes the table's columns with the kind of study.
4. Compute the points in a [task](user-guide/threads.md#reusable-loading-tasks), which
   [enables and disables](user-guide/threads.md#disable-views-while-a-task-runs) the Run, Stop, and
   Continue buttons. The task writes the points to a
   [SQLite model](user-guide/sqlite-model.md) once a second, and the model's change signal
   updates the progress bar, the charts, the table, and the report.
5. Draw the curves with a [reference line](widgets/charts.md#reference-lines), the grid as a
   [heatmap](widgets/charts.md#heatmaps), and the draws as a
   [histogram](widgets/charts.md#histograms).
6. Build the report's [download](widgets/download.md) in a job, with the chart as an
   [image](widgets/charts.md#report-images).

The [model tests](../tests/test_heatsink_thermal.py) compare the model with the formula of a thin
fin, with a finer mesh, and with the power that the air takes. The
[study tests](../tests/test_heatsink_study.py) stop a study, save it, and continue it in another
app, without a window.

## Heat sink solver

[`heatsink/monitor.py`](../src/examples/heatsink/monitor.py) runs a solver, an existing program, and
follows how it converges. The solver, [`heatsink/solver.py`](../src/examples/heatsink/solver.py),
knows nothing of the app: it reads an input file, prints its residuals, and writes a result file.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra tui python -m examples.heatsink.monitor --case my-case
uv run --extra pyside6 python -m examples.heatsink.monitor --case my-case --backend qt
uv run --extra web python -m examples.heatsink.monitor --case my-case --backend web
```

`--case` names the folder of the case. Without it, the app uses `heat-sink-case` in the current
folder. The first run makes the folder.

For standalone use, put `monitor.py`, `solver.py`, and `thermal.py` in one folder. uv installs the
packages of the script's metadata, which has the `tui` extra. For Qt or the web, add the extra
from the same revision of ComposeUI:

```bash
uv run monitor.py --case my-case
uv run --with "composeui[pyside6] @ git+https://github.com/ehmoussi/composeui.git@7bdbbefa209f719e85422cdd8d87cc0bb71a06b9" monitor.py --backend qt
uv run --with "composeui[web] @ git+https://github.com/ehmoussi/composeui.git@7bdbbefa209f719e85422cdd8d87cc0bb71a06b9" monitor.py --backend web
```

| Textual | Qt | Web |
| --- | --- | --- |
| ![The heat sink solver on Textual](images/heatsink_monitor-textual.png) | ![The heat sink solver on Qt](images/heatsink_monitor-qt.png) | ![The heat sink solver on the web](images/heatsink_monitor-web.png) |

1. **Describe the heat sink** in the form. A higher mesh refinement takes more iterations.
2. **Choose the files** in the table, if the names there don't suit you. Their paths are relative to
   the folder of the case, and stay in it.
3. **Run** writes the input file, in place of the one before, and starts the solver. The console
   shows its output, and the chart its residuals.
4. **Stop** ends the solver, which leaves no result. Change the form, and run it again.

An input that the solver refuses, such as 60 fins of 1 mm on a base of 60 mm, shows the solver's own
message in the console. When you start the app again on the same folder, the form takes the values
of `case.json`.

The result, `heat-sink.vtu`, holds the temperature of each cell. Open it with the
[heat sink results](#heat-sink-results), or with ParaView. It has no groups of cells and no
displacement, so the results app shows no curve and no deformation for it.

To follow a solver on another machine, copy the three scripts there, and start the app in an SSH
session. The run ends with the app: before you quit, the app asks. If the connection drops, the run
can stop, or go on without the app: a terminal multiplexer, such as `tmux`, keeps both. For a
computation of many hours, use a tool that runs programs apart from the app, such as a scheduler.

The app shows how to:

1. [Run an external program](user-guide/threads.md#run-an-external-program) in a task, with its
   output in a [console](widgets/text-editor-and-console.md#console).
2. Read the residuals in the output, whose text can end in the middle of a line, and draw them on a
   [log axis](widgets/charts.md#axes).
3. [Disable the form](user-guide/threads.md#disable-views-while-a-task-runs) during a run, stop the
   run with a button, and
   [ask before the app quits](user-guide/threads.md#ask-before-a-calculation-is-stopped) during a
   run, on Qt and Textual.
4. Pick [each path by its row's kind](widgets/table-cells.md#paths-by-the-rows-kind), within one
   folder.
5. Add a [command-line option](user-guide/main-view.md#command-line-options-of-your-own).
6. Run one solver at a time when several sessions of a web server share the folder, with a
   [limit on the jobs](user-guide/threads.md#a-limit-on-the-jobs-that-run-at-once).

The [tests](../tests/test_heatsink_monitor.py) compare the curve and the result file with the model.
They stop a run, run again, and give the app a line of output in two parts.

## Heat sink results

[`heatsink/results.py`](../src/examples/heatsink/results.py) shows the temperature of a heat sink
in 3D, and how the heat deforms it. It needs the `vtk` extra on every backend: VTK reads the files,
and draws the mesh on Qt.

```bash
uv run python -m examples.heatsink.results   # qt; or --backend web, or textual: without the 3D view
```

Textual shows the sidebar, the camera buttons, which do nothing there, and the curve of a group.

For standalone use, copy `results.py` alone. uv installs the packages of the script's metadata, and
the script downloads the results that are not beside it:

```bash
uv run results.py   # qt; or --backend web
```

| Qt | Web |
| --- | --- |
| ![The temperature of the whole heat sink on Qt](images/heatsink_results-qt.png) | ![A fin of the heat sink and the temperature along its height on the web](images/heatsink_results-web.png) |

"Result" opens the heat sink of 12 fins or of 24 fins. "Open a VTU file" opens one of yours:
VTU is VTK's format for unstructured meshes, which ParaView reads and writes. Then:

- **Color by** colors the part by its groups, or by a field: the temperature, or the displacement,
  its magnitude or one of its components.
- **Group** shows one group in color, such as "Fin 6", among the other cells. When the field has its
  values on the points, a curve shows its mean at each height of the group. The heat source is in
  the middle of the base, so the fins in the middle are the hottest.
- **Other cells** shows the cells outside the group transparent, in grey, or hidden. **Cell edges**
  draws the edges.
- **Deformation scale** magnifies the displacement. Each point moves by less than 0.06 mm, and the
  part grows almost evenly. At a scale of 200 or more, the base bends a little, and the outer fins
  lean toward the middle.
- **Front**, **Top** and **Iso** set the camera. **Save Image** saves what the view shows.

[`scripts/heat_sink_results.py`](../scripts/heat_sink_results.py) wrote the two results. The
temperature comes from the [heat sink study](#heat-sink-study)'s model, which is in 2D: the script
repeats the section along the depth, so the temperature doesn't change along the depth. The script
computes the displacement of a section that expands freely, with finite elements.

The app shows how to:

1. Read a file in a [task](user-guide/threads.md#reusable-loading-tasks), and make a `Mesh` of it
   with [`Mesh.from_vtk`](widgets/meshes.md#meshes-from-other-libraries). A VTU file has no
   groups of cells: the app takes each array of integers on the cells that holds 0s and 1s as a
   group.
2. Color the mesh by a [field](widgets/meshes.md#fields), with its legend and its
   [color scale](widgets/color-scales.md).
3. Show a [group](widgets/meshes.md#camera-groups-and-edges) in color, and the other cells
   transparent, in grey or hidden, with a [reactive method](user-guide/reactive-methods.md) that
   reads the sidebar.
4. Magnify the [deformation](widgets/meshes.md#deformation) with a slider.
5. Set the camera to a [preset view](widgets/meshes.md#camera-groups-and-edges) with buttons, and
   save the [image of the view](widgets/meshes.md#the-image-of-the-view).
6. Take the user's own file with a [file upload](widgets/file-upload.md), and show in
   place of the mesh why a file can't be read, with the task's `show_state`.

The [tests](../tests/test_heatsink_results.py) compare a fin's curve with the model, and its growth
with the expansion of its temperature. They also open a user's file, and files that can't be read.

## Widget gallery

[`gallery.py`](../src/examples/gallery.py) shows every public view of ComposeUI, a page per family,
each view in a card above the code that makes it. Its views also make the screenshots of the
[widget catalog](widgets.md).

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.gallery
uv run --extra pyside6 python -m examples.gallery --backend qt
uv run --extra tui python -m examples.gallery --backend textual
```

For standalone use, copy `gallery.py` alone. uv installs the packages of the script's metadata,
which has the `web` extra. For Qt or Textual, add the extra from the same revision of ComposeUI:

```bash
uv run gallery.py
uv run --with "composeui[pyside6] @ git+https://github.com/ehmoussi/composeui.git@48edf763ec7f8282201a02c3704d3649348ee3f0" gallery.py --backend qt
uv run --with "composeui[tui] @ git+https://github.com/ehmoussi/composeui.git@48edf763ec7f8282201a02c3704d3649348ee3f0" gallery.py --backend textual
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The charts of the widget gallery on the web](images/gallery-web.png) | ![The charts of the widget gallery on Qt](images/gallery-qt.png) | ![The charts of the widget gallery on Textual](images/gallery-textual.png) |

The sidebar lists the pages, each with its count of views: fields, forms, buttons and links,
text and results, tables, charts, maps, drawings and 3D, layouts, dialogs, and the window. On a
backend that doesn't render a view, its card shows only its code: Textual has no map and no 3D
view. Qt draws the 3D view with VTK, which the `vtk` extra installs. Without it, Qt shows the
view's description. The cards of the Window page hold a label only: the window itself shows these
views.

The app shows how to:

1. Make each view with one short method, whose source the card shows, or from a table of options,
   for the fields and their form rows.
2. Color a chart's series, fill under a line, draw it in steps or dashed, leave a gap at a NaN, and
   add dots ([Colors, fill, steps, and height](widgets/charts.md#colors-fill-steps-and-height)).
3. Put a header over two columns, a header before each row, a cell over two rows, and a link to a
   page in a table's cells
   ([How cells and headers look](widgets/tables.md#how-cells-and-headers-look)).
4. Read a file again with the reload button of a
   [file path](widgets/file-and-folder-paths.md#file-path-input), and ask before a
   [save path](widgets/file-and-folder-paths.md#save-path-input) replaces a file, with
   `MainView.write_file`.
5. Open each [dialog](widgets/organizing-the-window.md#dialogs) from a button, and show views
   built from records with a [list of views](widgets/organizing-the-window.md#a-list-of-views).
6. Fill the window with menus, a toolbar, a ribbon, a sidebar of pages with badges, and status
   zones ([The main view](user-guide/main-view.md)).

The [tests](../tests/test_gallery.py) check that the gallery has a card for each public view, and
that each page shows its cards on each backend.

## Pipe form

[`pipeform.py`](../src/examples/pipeform.py) is a form that describes two pipes: a main pipe
and an incident pipe.

```bash
uv run python -m examples.pipeform   # web; or --backend qt, or textual
```

On Qt:

![The pipe form on Qt](images/pipeform-qt.png)

On Textual:

![The pipe form on Textual](images/pipeform-textual.png)

On the web:

![The pipe form on the web](images/pipeform-web.png)

It shows:

- [forms](user-guide/forms.md#forms-and-their-fields) with labeled rows: text, float
  inputs, a check box, a radio group, a combobox, and a comment of several lines.
- checks on a row, such as the name, and across rows, such as a main pipe that must
  fit the incident pipe.
- three [pages](widgets/organizing-the-window.md#pages): Inputs, Results (a read-only table of
  the dimensions), and Help (a [Markdown](widgets/showing-results.md#markdown) page).
- a Pipe menu, whose Reset Dimensions asks for a
  [confirmation](widgets/organizing-the-window.md#dialogs) first.
- the File menu, which saves and loads the study as a `.pipe` file.
- a [French translation](user-guide/translation.md) and a Language menu. To start in
  French, add `--language fr`.

## Markdown viewer

[`markdownviewer.py`](../src/examples/markdownviewer.py) shows a Markdown file.

```bash
uv run python -m examples.markdownviewer --markdown README.md   # web; or --backend qt, or textual
```

On Qt:

![The Markdown viewer on Qt](images/markdownviewer-qt.png)

On Textual:

![The Markdown viewer on Textual](images/markdownviewer-textual.png)

On the web:

![The Markdown viewer on the web](images/markdownviewer-web.png)

It shows:

- a [Markdown view](widgets/showing-results.md#markdown).
- an [option of the app's own](user-guide/main-view.md#command-line-options-of-your-own):
  `--markdown`, beside the options of the backend.
- a [file path input](widgets/file-and-folder-paths.md#file-path-input) at the top: the user
  types the path of a file, or picks the file with the "…" button. On the web, the browser uploads
  it. The reload button reads the file again, for example after the user edits it.
- a [notification](user-guide/main-view.md#notifications) that says why a file can't be read.
- an app without studies: `has_file_menu = False` leaves out the File menu.

## Study inputs

[`studyinputs.py`](../src/examples/studyinputs.py) lists the files and folders of a study,
which the study reads or writes.

```bash
uv run python -m examples.studyinputs --study ~/studies/beam   # web; or --backend qt, or textual
```

On Qt:

![The study inputs on Qt](images/studyinputs-qt.png)

On Textual:

![The study inputs on Textual](images/studyinputs-textual.png)

On the web:

![The study inputs on the web](images/studyinputs-web.png)

It shows:

- a table with a [combobox](widgets/table-cells.md#widgets-in-cells) of each row's kind: an input
  file, an input folder, an output file, or an output folder.
- [paths by the row's kind](widgets/table-cells.md#paths-by-the-rows-kind): the "…" button of a
  row's path picks a file, a folder, or a file to write, as its kind says. When the user
  changes the kind, the button follows. An output file may not exist yet, and picking one
  that exists asks first.
- [relative paths](widgets/file-and-folder-paths.md#relative-paths): the paths start from the
  study's folder, `--study`, whatever folder the app started in. The line under the table shows
  where the selected row's path leads (`cell_widgets[PATH].for_row(cells).path(text)`).
- on the web, the "…" button lists the study's folder: its `server_roots`.
- "Save summary" writes the table's rows to the text file of the
  [save path input](widgets/file-and-folder-paths.md#save-path-input) beside it. Over a file that
  exists, [`write_file`](widgets/organizing-the-window.md#replacing-a-file) asks first,
  unless the user already agreed in the field's "…" picker. A
  [notification](user-guide/main-view.md#notifications) says why the file can't be written.

## Task view

[`taskview.py`](../src/examples/taskview.py) runs 25 tasks side by side in threads.

```bash
uv run python -m examples.taskview   # web; or --backend qt, or textual
```

On Qt:

![The task view on Qt](images/taskview-qt.png)

On Textual:

![The task view on Textual](images/taskview-textual.png)

On the web:

![The task view on the web](images/taskview-web.png)

It shows:

- [jobs](user-guide/threads.md): each task is a function that
  runs in a thread and never touches a view. Its job emits the status of the task on the main
  thread, where the views show it. A button cancels the jobs.
- a configuration form with an
  [integer input](widgets/text-number-and-date-fields.md#integer-input) and a
  [slider](widgets/text-number-and-date-fields.md#slider).
- a [progress bar](widgets/basic-widgets.md#progress-bar) of the tasks done. A study doesn't save
  the bar: a callback of `loaded` counts it again from the metrics, which a study saves.
- [metrics](widgets/showing-results.md#metric) that count the tasks. Once a run is over, they
  show how each count changed since the last run. More failed tasks shows red.
- a [step chart](widgets/charts.md#colors-fill-steps-and-height) of the tasks running over the
  time of the run.
- an [expander](widgets/basic-widgets.md#expander) with the table of the tasks, which collapses to
  leave only the metrics and the chart.
- [widgets in cells](widgets/table-cells.md#widgets-in-cells): the Retry button of a task
  runs it again. The error of a failed task is a link that opens a dialog with its details.
- a [French translation](user-guide/translation.md) and a Language menu.

## Pipe chart

[`pipechart.py`](../src/examples/pipechart.py) plots the pressure drop of a pipe against its
flow rate.

```bash
uv run python -m examples.pipechart   # qt; or --backend textual, or web
```

On Qt:

![The pipe chart on Qt](images/pipechart-qt.png)

On Textual:

![The pipe chart on Textual](images/pipechart-textual.png)

On the web:

![The pipe chart on the web](images/pipechart-web.png)

It shows:

- a [line chart](widgets/charts.md): each click on Add Curve plots one curve for the
  diameter in the form, with its own flow rates.
- a gap in a curve: between laminar and turbulent flow neither law holds, so the curve
  leaves a gap there (a NaN).
- [scatter series](widgets/charts.md#kinds-of-chart): Add Measurements plots, as dots over the
  curves, what a test rig measured on that pipe.
- a [reference line](widgets/charts.md#reference-lines) at the pressure of the pump.
- [tabs](widgets/organizing-the-window.md#tabs): the chart on one tab, and the measurements in a
  [table of records](widgets/tables.md#a-table-of-records) on the Measurements tab,
  each against the computed drop.
- [how cells and headers look](widgets/tables.md#how-cells-and-headers-look) on the
  Measurements tab:
  - the pipe's cell spans the rows of its measurements.
  - "Pressure Drop (kPa)" is a header over "Measured" and "Computed".
  - a computed drop that the model cannot give (NaN, in transitional flow) is red.
  - a deviation over 10 % is orange, with a warning mark.
  - the Kept check box of a NaN row is disabled: that measurement cannot be compared with
    the model.
  - a summary under the table shows the measurements kept, with a header before each row.
- [widgets in cells](widgets/table-cells.md#widgets-in-cells): the Curves tab lists every
  curve. A check box shows or hides the curve, and the box in the header shows or hides them all. A
  combobox draws the curve as a line, in steps, or as dots.

## Pipe catalogue

[`pipecatalogue.py`](../src/examples/pipecatalogue.py) is a catalog of pipes, kept in a
SQLite database.

```bash
uv run python -m examples.pipecatalogue   # web; or --backend qt, or textual
```

On Qt:

![The pipe catalogue on Qt](images/pipecatalogue-qt.png)

On Textual:

![The pipe catalogue on Textual](images/pipecatalogue-textual.png)

On the web:

![The pipe catalogue on the web](images/pipecatalogue-web.png)

It shows:

- a [SQLite model](user-guide/sqlite-model.md): the pipes are rows of the
  model's database, not view state. The database checks every pipe added or changed: a name,
  positive dimensions, and a wall thinner than the radius. A SQL view computes the mass of each pipe
  from its material.
- a [sidebar](widgets/organizing-the-window.md#sidebar) with a form that adds a pipe.
- a [list of views](widgets/organizing-the-window.md#a-list-of-views): an
  [expander](widgets/basic-widgets.md#expander) per pipe, with its Edit and Delete buttons. A query
  filters the list by material, radius, and installation date.
- a [tree](widgets/basic-widgets.md#tree) of the pipes by material, beside the list, in
  [resizable panes](widgets/organizing-the-window.md#resizable-panes). The materials are bold. A
  pipe has a done mark when its installation date is known, and a warning mark until then. When the
  user selects a pipe in the tree, its expander expands.
- a [form dialog](widgets/organizing-the-window.md#form-dialogs) that edits a pipe. Its
  [Apply button](widgets/organizing-the-window.md#buttons-and-checks-of-a-dialog) saves the
  pipe, says so in the dialog, and leaves the dialog open. The dialog checks that no other pipe has
  the name, and shows why the database refuses a pipe.
- a [date input](widgets/text-number-and-date-fields.md#date-input) for the installation date of
  a pipe.
- studies saved as a `.pipes` file with the views and the database. A study saved before
  pipes had an installation date gets the column, empty, when it opens, through a
  migration (`CatalogueDatabase.migrations`).

## Pipe sweep

[`pipesweep.py`](../src/examples/pipesweep.py) sweeps the outer radius of a pipe under
pressure, and finds the hoop stress in its wall at each radius.

```bash
uv run python -m examples.pipesweep   # web; or --backend qt, or textual
```

On Qt:

![The pipe sweep on Qt](images/pipesweep-qt.png)

On Textual:

![The pipe sweep on Textual](images/pipesweep-textual.png)

On the web:

![The pipe sweep on the web](images/pipesweep-web.png)

It shows:

- a [job](user-guide/threads.md) that works in a thread, one
  radius at a time, and [writes each run](user-guide/sqlite-model.md#write-from-a-job) to the
  model's database when the run is done. The job never touches a view. The `changed` signal of each
  write is emitted on the main thread, where the views show the runs written so far. Cancel stops
  the sweep after the current run.
- a form that checks the sweep before it starts, such as a wall thinner than the minimum
  radius.
- a [progress bar](widgets/basic-widgets.md#progress-bar) of the current sweep, and two
  [tabs](widgets/organizing-the-window.md#tabs): a [line chart](widgets/charts.md) of the
  runs, and a table of them.
- the File menu, which saves and opens the runs with the views as a `.sweep` file. A study
  doesn't save the progress bar: a callback of `loaded` shows the runs of the study opened on it.
- a [French translation](user-guide/translation.md) and a Language menu. To start in
  French, add `--language fr`.

## Large table

[`largetable.py`](../src/examples/largetable.py) shows a million made-up sensor readings,
kept in SQLite, in a large table.

```bash
uv run python -m examples.largetable   # qt; or --backend web, or textual
uv run python -m examples.largetable --rows 100000   # fewer readings, a faster start
```

On Qt:

![A million readings on Qt](images/largetable-qt.png)

On Textual:

![A million readings on Textual](images/largetable-textual.png)

On the web:

![A million readings on the web](images/largetable-web.png)

It shows:

- a [large table](widgets/large-tables.md): a `SourceTableView` on a
  [`SqliteSource`](widgets/large-tables.md#rows-in-sqlite) of the readings. SQLite sorts and
  filters them, indexed by the columns that sort; each backend draws the rows on screen alone, and
  reads them as the user scrolls. Python keeps the shown rows' ids, never the readings.
- a [job](user-guide/threads.md) writing the readings into the
  [SQLite model](user-guide/sqlite-model.md), a batch at a time: the window
  shows at once, and the table fills once they are written.
- a sort by a click on a header, and the table's
  [filter bar](widgets/tables.md#sorting-and-filtering): a search in the text columns,
  and a filter on any column. On Qt and Textual, a job orders the rows, the window staying
  responsive. The label says how many rows pass and how long SQLite took to order them, once the
  table's `ordered` emits.
- a selection of several rows: the label under the table counts them, and shows the
  reading that a double click or Enter activates. Ctrl+C copies them, to paste in a
  spreadsheet.
- an export of the rows shown to a CSV file: a job writes it on Qt and Textual, and the
  status bar says when it's done; the web downloads it.
- an [option of the app's own](user-guide/main-view.md#command-line-options-of-your-own):
  `--rows`, the readings to make up (1,000,000 by default).
- a study that saves the readings with the model, and the table's settings with the views.
  Opened with `-f`, it shows its own readings: none are made up.

## First dashboard

[`uberdashboard.py`](../src/examples/uberdashboard.py) is a first dashboard from a CSV file: the
Uber pickups of September 2014 in New York City, filtered by base, day, and hour.

```bash
uv run python -m examples.uberdashboard   # web; or --backend qt, or textual
```

It needs Polars, which reads the CSV file in a job each time that the app starts. It has no File
menu. These screenshots use made-up rows. The street map needs a network connection for its
tiles. Textual shows no map.

On Qt:

![First dashboard on Qt](images/uberdashboard-qt.png)

On Textual:

![First dashboard on Textual](images/uberdashboard-textual.png)

On the web:

![First dashboard on the web](images/uberdashboard-web.png)

It shows:

- a [sidebar](widgets/organizing-the-window.md#sidebar) of
  [filters of the frame's columns](user-guide/dashboards.md#filters-of-a-frames-columns): a
  [multi-combobox](widgets/choices.md#choices-of-several-values) of the bases, a
  [date range](widgets/text-number-and-date-fields.md#date-range) of the days, and a
  [range slider](widgets/text-number-and-date-fields.md#range-slider) of the hours.
  `fill_filters` gives them their values from the whole frame, and `filtered` gives the rows that
  they keep.
- a [loading task](user-guide/threads.md#reusable-loading-tasks) that reads the CSV file once
  for every session ([shared data](user-guide/threads.md#data-shared-by-the-sessions)), and
  two [reactive methods](user-guide/reactive-methods.md) that read its result: one fills the
  filters, the other shows the rows that they keep.
- a row of [metrics](widgets/showing-results.md#metric): the pickups, the bases, and the busiest
  hour.
- a [bar chart](widgets/charts.md#kinds-of-chart) of the pickups by hour, which
  [`counts_of`](user-guide/dashboards.md#counts-for-a-bar-chart) counts.
- a [map](widgets/maps.md) of at most 10,000 of the pickups, on Qt and the web.
- a [large table](widgets/large-tables.md) of the rows, which
  [`show_frame`](user-guide/dashboards.md#a-frame-in-a-table) shows. Its filter bar offers every
  column.
- a [download](widgets/download.md) of the rows as CSV, which
  [`frame_content`](user-guide/dashboards.md#download-a-frame) writes as the user receives it.

## Uber pickups

[`uberpickups.py`](../src/examples/uberpickups.py) explores the Uber pickups of September 2014
in New York City, after Streamlit's tutorial.

```bash
uv run python -m examples.uberpickups   # web; or --backend qt, or textual
```

These screenshots use made-up rows. The street map needs a network connection for its
tiles. Textual shows no map.

On Qt:

![Uber pickups on Qt](images/uberpickups-qt.png)

On Textual:

![Uber pickups on Textual](images/uberpickups-textual.png)

On the web:

![Uber pickups on the web](images/uberpickups-web.png)

It shows:

- a [CSV URL](user-guide/csv-import.md#csv-urls) imported into a typed SQLite table, in a
  [database shared by every session](user-guide/sqlite-model.md#filled-once-read-only),
  read-only. Its `fill` downloads the CSV file once, as the first session starts: on the web,
  the other sessions wait for it, then read the same rows. A study keeps only the hour and the
  check box.
- a [loading task](user-guide/threads.md#reusable-loading-tasks) that waits for the rows in
  a job (`ready`). `Task.show_state` shows its state in a status line: the count of rows read,
  or the error. It shows the chart and the map once the task has a result.
- [reactive methods](user-guide/reactive-methods.md) that give the table, the chart, and the
  map their data, with no callback. One shows the task's result in the chart. One follows the
  slider: it gives the table the rows of the hour, marks the hour on the chart, and starts the
  query of the map's points. One shows the points in the map. If the query fails, the map is
  empty, and a line above it shows the error.
- a [bar chart](widgets/charts.md#kinds-of-chart) of the pickups per hour, which counts
  all the rows. `bar_chart`, from `composeui.core.dashboard`, sets its hours. A
  vertical [reference line](widgets/charts.md#reference-lines) marks the slider's hour.
  The counts do not change with the slider.
- a [sidebar](widgets/organizing-the-window.md#sidebar) of filters: a check box, and a
  [slider](widgets/text-number-and-date-fields.md#slider) of the hour, 11 at the start. The
  slider is a [form row](user-guide/forms.md#forms-and-their-fields) with its label, straight in the
  sidebar, without a form around it.
- a [map](widgets/maps.md) of the pickups of the slider's hour, on Qt and the web. The
  map shows at most 10,000 of them, sampled in the order of the rows. A move of the slider
  queries the saved rows again for the map only, in a task that
  [`start_latest`](user-guide/threads.md#run-the-latest-call-only) starts: the map shows the
  pickups of the latest hour. The map fits the pickups, and keeps the viewport once the user
  pans or zooms.
- an [index](user-guide/csv-import.md#a-csv-table) on the hour of each row, so that a move of
  the slider reads only the rows of that hour.
- a `DashboardView`: a [wide main view](widgets/organizing-the-window.md#page-width)
  without pages. This one keeps the File menu, so that a study saves the hour.
- the raw data in a [large table](widgets/large-tables.md), with the rows of the slider's hour. Its
  [`SqliteSource`](widgets/large-tables.md#rows-in-sqlite) selects them with its own query. Its
  [filter bar](widgets/large-tables.md#sorting-and-filtering-a-large-table) filters them further,
  such as by base, and keeps its filters when the hour changes. `CheckBoxMixin.shows` shows the
  table only while the sidebar's check box is checked.

## Uber pickups on a dataframe

[`uberpickupsframe.py`](../src/examples/uberpickupsframe.py) is the
[Uber pickups](#uber-pickups) app, with its rows in a Polars frame instead of SQLite.

```bash
uv run python -m examples.uberpickupsframe   # web; or --backend qt, or textual
```

It needs Polars. It reads the CSV file in a job, once per process: on the web, every session gets
a clone of the same frame ([shared data](user-guide/threads.md#data-shared-by-the-sessions)).
It has no File menu, because a study would keep no rows. The table shows the CSV's
own columns. [`counts_of`](user-guide/dashboards.md#counts-for-a-bar-chart) counts the pickups
by hour. Polars selects the pickups of the slider's hour for the table, and samples them for the
map.

These screenshots use made-up rows. The street map needs a network connection for its
tiles. Textual shows no map.

On Qt:

![Uber pickups on a dataframe on Qt](images/uberpickupsframe-qt.png)

On Textual:

![Uber pickups on a dataframe on Textual](images/uberpickupsframe-textual.png)

On the web:

![Uber pickups on a dataframe on the web](images/uberpickupsframe-web.png)

It shows:

- a [large table](widgets/large-tables.md) on a
  [`DataFrameSource`](widgets/large-tables.md#rows-in-a-dataframe) of the pickups of the
  slider's hour, which [`show_frame`](user-guide/dashboards.md#a-frame-in-a-table) shows:
  Polars sorts, searches, and filters them.
- a [loading task](user-guide/threads.md#reusable-loading-tasks) that only reads the CSV
  file, once for every session. Two [reactive methods](user-guide/reactive-methods.md) read its
  result, a frame, on the main thread. One gives the chart its series. The other follows the slider:
  it gives the table and the map the pickups of the hour, and marks the hour on the chart. The model
  keeps no copy of the frame.
- the status line, the chart, the map, and the sidebar of [Uber pickups](#uber-pickups).
  The chart's series comes from [`Series.bars`](widgets/charts.md#kinds-of-chart), and
  the map's points from the frame, with
  [`points_of`](widgets/maps.md#coordinates-points-and-viewport).

## Figure viewer

[`figureviewer.py`](../src/examples/figureviewer.py) redraws a Matplotlib figure as a slider moves.

```bash
uv run python -m examples.figureviewer   # web; or --backend qt, or textual
```

It needs the `report` extra, for Matplotlib. An image suits a figure that the analysis already
makes. For a chart with hover and zoom, and in a terminal, use a
[`ChartView`](widgets/charts.md).

On Qt:

![The figure viewer on Qt](images/figureviewer-qt.png)

On Textual:

![The figure viewer on Textual](images/figureviewer-textual.png)

On the web:

![The figure viewer on the web](images/figureviewer-web.png)

It shows:

- an [image](widgets/showing-results.md#image) from a file: a logo, with a `height`.
- an [image](widgets/showing-results.md#image) of a Matplotlib figure, with `show_figure`.
  Textual shows each image's description, unless it can
  [draw the image in pixels](widgets/showing-results.md#image).
- a [slider](widgets/text-number-and-date-fields.md#slider) that starts a
  [task](user-guide/threads.md#reusable-loading-tasks) with `start_latest`, so only the latest
  value shows.
- `MainView.loaded`, which draws the figure again after a study opens, as a study does not save
  an image.

## Batman

[`batman.py`](../src/examples/batman.py) draws the Batman logo on a chart.

```bash
uv run python -m examples.batman   # qt; or --backend web, or textual
```

On Qt:

![The Batman logo on Qt](images/batman-qt.png)

On Textual:

![The Batman logo on Textual](images/batman-textual.png)

On the web:

![The Batman logo on the web](images/batman-web.png)

It shows:

- [series colors and fills](widgets/charts.md#colors-fill-steps-and-height): a yellow oval and
  the edges of the bat in black, each series in the color of the logo, whatever the theme.
- [clicks on a chart](widgets/charts.md#clicks-on-a-chart): `clicked` emits the point, and the
  view says whether it is on the bat. Textual draws the logo too, but a terminal has no
  pointer to click it with.

## Cantilever beam

[`beam.py`](../src/examples/beam.py) shows a cantilever beam of hexahedra in a 3D view, clamped
at one end and loaded at the other. It needs the `vtk` extra on Qt, and the `mesh` extra on the
web.

```bash
uv run python -m examples.beam   # qt; or --backend web, or textual: the sidebar alone
```

On Qt:

![A beam in 3D, its two ends in color and the rest transparent, on Qt](images/beam-qt.png)

On the web:

![A beam in 3D, its two ends in color and the rest transparent, on the web](images/beam-web.png)

It shows:

- [the mesh and its groups](widgets/meshes.md#the-mesh-and-its-groups): a `Mesh` of
  hexahedra built with NumPy, with a group for each end and one for the top layer.
- [shown groups and other cells](widgets/meshes.md#camera-groups-and-edges): the sidebar
  picks the groups in color, and how the other cells show: transparent, in grey, or hidden.
  It also turns the edges on and off.
- [a new mesh](widgets/meshes.md#the-mesh-and-its-groups): the slider makes a beam of
  another length, which the view fits unless the user moved the camera.
- [fields](widgets/meshes.md#fields): "Color by" colors the whole beam by the displacement
  of its points under the load, or by the bending stress at the
  [corners of its cells](widgets/meshes.md#values-at-the-corners-of-each-cell), with the
  legend of the scale. "Component" picks DX, DY, DZ or the magnitude of the displacement. The
  stress takes a diverging scale: blue in compression, red in tension.
- [deformation](widgets/meshes.md#deformation): "Deformed" bends the beam by its
  displacement, and "Deformation scale" magnifies it, 20 times by default.
  The view fits the bent beam unless the user moved the camera.
- [the user's camera](widgets/meshes.md#camera-groups-and-edges): when the user stops
  rotating the beam, the sidebar shows where the camera is. "Fit the beam" sets `camera` to
  `None`.

## Web hello

[`webhello.py`](../src/examples/webhello.py) is a small form on the
[web backend](user-guide/web-backend.md) only.

```bash
uv run python -m examples.webhello
```

![The web hello form on the web](images/webhello-web.png)

It serves http://127.0.0.1:8000. It shows:

- an application built as a `WebApplication` subclass, without `run`.
- a form with a text input, a float input, a radio group, and a combobox, with checks
  on the name and the age.
- one keystroke that updates the status bar, the log of the row, and a summary label at
  once.

## Textual demo

[`textual_demo.py`](../src/examples/textual_demo.py) is a small form in a terminal.

```bash
uv run python -m examples.textual_demo   # textual; or --backend qt, or web
```

On Qt:

![The Textual demo on Qt](images/textual_demo-qt.png)

On Textual:

![The Textual demo on Textual](images/textual_demo-textual.png)

On the web:

![The Textual demo on the web](images/textual_demo-web.png)

It shows a form with a text input, a float input, and a radio group. A change of shape
shows a message in the status bar. It starts on Textual: `run(...,
default_backend=RendererType.TEXTUAL)`.
