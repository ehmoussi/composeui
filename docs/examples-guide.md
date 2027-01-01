# Examples guide

The example apps in [`src/examples/`](../src/examples/) show ComposeUI's features in
complete apps. This guide says what each example shows, and how to run it. Each section
has a screenshot of the example on each backend that shows it. The
[user guide](user-guide.md) and the pages of [Widgets](widgets.md) explain each feature. The
examples live in the repository.
The [earthquakes dashboard](#world-earthquakes), its [application](#earthquake-sequences), the
[data explorer](#data-explorer), the [earthquake analysis](#earthquake-analysis),
[Vélib' live](#vélib-live), the [heat sink study](#heat-sink-study), the
[heat sink results](#heat-sink-results), and the [widget gallery](#widget-gallery) also run as
standalone scripts.

## Contents

- [Run an example](#run-an-example)
- [Overview](#overview)
- [Where to start](#where-to-start)
- [World earthquakes](#world-earthquakes)
- [Earthquake sequences](#earthquake-sequences)
- [Data explorer](#data-explorer)
- [Earthquake analysis](#earthquake-analysis)
- [Vélib' live](#vélib-live)
- [Heat sink study](#heat-sink-study)
- [Heat sink solver](#heat-sink-solver)
- [Heat sink results](#heat-sink-results)
- [Widget gallery](#widget-gallery)
- [Pipe catalogue](#pipe-catalogue)
- [Uber pickups](#uber-pickups)

## Run an example

Clone the repository, and install in it the extras of the backends that you want (see the
[README](../README.md#installation)). Then run an example as a module:

```bash
uv run python -m examples.gallery --backend qt
```

`--backend` takes `qt`, `textual`, or `web`. Without `--backend`, the `COMPOSEUI_BACKEND`
environment variable picks the backend. Without both, each example starts its own default
backend, which the [overview](#overview) gives. `--help` lists the other
options, such as `--language` and `-f FILE`.

## Overview

| Example | Default backend | Shows |
| --- | --- | --- |
| [`earthquakes/dashboard.py`](../src/examples/earthquakes/dashboard.py) | web | The world's earthquakes of a year: dashboard filters, metrics, a map colored by depth, a histogram, a bar chart of the depth classes, a line chart, and a large table exported as CSV |
| [`earthquakes/application.py`](../src/examples/earthquakes/application.py) | web | The earthquakes dashboard grown into an application: pages grouped in sections of a side list, the aftershock sequences of a catalogue of a million events, a tree beside a record table with a menu and details on each row, a form dialog, a confirm dialog, a SQLite study, a notification, a French translation |
| [`dataexplorer.py`](../src/examples/dataexplorer.py) | web | A profile of a CSV or Parquet file, or of the earthquake catalogue: a drop area, a reusable task, a summary of each column, a histogram, a heatmap of correlations, a large table colored by a scale and exported, pandas or Polars through Narwhals |
| [`earthquakes/analysis_app.py`](../src/examples/earthquakes/analysis_app.py) | web | A notebook's functions given an app: a module without ComposeUI, called in a task that keeps the latest choice only, a Matplotlib figure as an image, a click on a log chart, a Markdown report downloaded with its figures |
| [`velib.py`](../src/examples/velib.py) | web | Paris's bike-sharing stations live: a service that reads a feed for every session, a repeating task, metrics and their trend, a map and a chart updated at each reading, a map and a table that share one selection, districts colored by value, alarms in a table with cell states and a button, a history the app keeps |
| [`heatsink/study.py`](../src/examples/heatsink/study.py) | web | A design study of a heat sink: a checked form and its drawing, a sweep, a grid, or a Monte-Carlo draw set in a table, a job stopped and continued, points in a SQLite study, curves with a limit, a heatmap, a histogram, a report with its figure |
| [`heatsink/monitor.py`](../src/examples/heatsink/monitor.py) | textual | An external solver followed from a terminal: its input file written from a form, a table of the case's files, its output in a console, its residuals on a log scale as they come, a clean stop, an option of the app's own |
| [`heatsink/results.py`](../src/examples/heatsink/results.py) | qt | The results of a computation in 3D: VTU files read with VTK, a mesh colored by its groups or by a field with its legend, the colors that the user chooses, a stress on the cells' corners, a group among the other cells, a deformation, preset views, two results compared under one camera, an image, and a curve along a fin's height |
| [`gallery.py`](../src/examples/gallery.py) | web | Every public view, a page per family, each above the code that makes it: series colors, fills, steps, dots and gaps; header groups, row headers, a cell over two rows and a link in a table; a reload button; a question before a file is replaced; the window's menus, toolbar, ribbon and status zones |
| [`pipecatalogue.py`](../src/examples/pipecatalogue.py) | web | A SQLite model, a sidebar, a list of views, a tree, resizable panes, a form dialog, a date input |
| [`uberpickups.py`](../src/examples/uberpickups.py) | web | A CSV URL loaded once into a SQLite database that the sessions share, reactive methods, a slider in a sidebar that filters a large table and a street map and marks a bar chart |

The tests in [`tests/`](../tests/) also run these examples, as
[Testing your app](user-guide/testing.md) shows. When you change an example, run its tests.

## Where to start

Start with [World earthquakes](#world-earthquakes) to see how to turn a dataframe into a
dashboard. [Earthquake sequences](#earthquake-sequences) grows it into an application, with pages
and a review that a study saves. [Dashboards from a dataframe](user-guide/dashboards.md) of the user
guide builds a smaller dashboard step by step.

Then read [Heat sink study](#heat-sink-study): a form with its checks, tabs, widgets in the cells
of a table, and a job whose points a SQLite study keeps. Read
[Building views](user-guide/building-views.md) and [Forms](user-guide/forms.md) of the user guide
first: the study uses what they explain.

The other examples each show one topic:

- [Pipe catalogue](#pipe-catalogue): a SQLite model that the user changes, with the views that
  follow it, the checks of the database, and a migration of the studies saved before.
- [Uber pickups](#uber-pickups): a million rows of a CSV file in a SQLite database that the
  sessions share, in a large table, a bar chart, and a map.
- [Data explorer](#data-explorer): a profile of a user's own file, with a summary of each
  column, a histogram, correlations, and its rows filtered and exported.
- [Earthquake analysis](#earthquake-analysis): an app around the functions and the Matplotlib
  figures that you already have, with a click on a chart and a report.
- [Vélib' live](#vélib-live): a service that the sessions share, a repeating task, and alarms
  that the user acknowledges.
- [Heat sink solver](#heat-sink-solver): an existing program that the app runs, follows, and stops,
  in a terminal.
- [Heat sink results](#heat-sink-results): a part in 3D read from result files: its groups, its
  temperature, its stress on the cells' corners, its deformation and its camera.
- [Widget gallery](#widget-gallery): every public view, with the code that makes it.

## World earthquakes

[`earthquakes/dashboard.py`](../src/examples/earthquakes/dashboard.py) shows the earthquakes of
magnitude 2.5 or more recorded worldwide in 2025. Select a magnitude range, a period, a depth
range, and the event types in the sidebar. On the web, a copy of the page's address opens the same
filters, with the table's sort, search, and filters (see
[Links that keep the state](widgets/organizing-the-window.md#links-that-keep-the-state)). The
script has 225 lines.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.earthquakes.dashboard
uv run --extra pyside6 python -m examples.earthquakes.dashboard --backend qt
uv run --extra tui python -m examples.earthquakes.dashboard --backend textual
```

From a copy of the `earthquakes` folder, run one of these commands in it. uv installs the
dependencies declared in the script, ComposeUI included.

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
deeper event has the color of 300 km. The points have an opacity of 0.8: their colors are
close to those of the legend, and the places where events overlap are darker. A stronger event is a
larger point. The pointer over an event shows its magnitude, depth, and place. A map of events all
around the world keeps the Pacific in the middle, so that its Ring of Fire shows whole. The
histogram counts the magnitudes in bins of 0.5.
A bar chart counts the events of each depth class: shallow, under 70 km, intermediate, and deep,
from 300 km. A line chart counts the events of each day.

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
[data shared by the sessions](user-guide/shared-by-sessions.md#data-shared-by-the-sessions),
[a frame in a table](user-guide/dashboards.md#a-frame-in-a-table) and its
[Export CSV](widgets/large-tables.md#cells-selection-copy-and-export),
[a map](widgets/maps.md) of
[points that carry data](widgets/maps.md#points-that-carry-data), a
[histogram](widgets/charts.md#histograms), a
[bar chart of counts](user-guide/dashboards.md#counts-for-a-bar-chart), a
[line chart on dates](widgets/chart-axes.md#dates-and-times), and
[links that keep the state](widgets/organizing-the-window.md#links-that-keep-the-state).

## Earthquake sequences

[`earthquakes/application.py`](../src/examples/earthquakes/application.py) grows the
[earthquakes dashboard](#world-earthquakes) into an application, to review the aftershock
sequences of the world's great earthquakes since 1970. The script has 494 lines, beside the
225 lines of the dashboard that it imports.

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
   [side list of pages](widgets/organizing-the-window.md#pages-in-a-side-list). The list groups
   the Overview page under Catalogue, and the Sequences and Report pages under Review.
2. Find the sequences once, in
   [data shared by the sessions](user-guide/shared-by-sessions.md#data-shared-by-the-sessions). Show
   them in a record table with [row details](widgets/table-rows.md#details-under-a-row) and a
   [row menu](widgets/table-rows.md#a-menu-on-each-row), beside a
   [tree](widgets/basic-widgets.md#tree) in
   [resizable panes](widgets/tabs-and-panes.md#resizable-panes).
3. Check the annotation in a [form dialog](widgets/dialogs.md#form-dialogs),
   and ask before a deletion in a [confirm dialog](widgets/dialogs.md).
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
script has 262 lines.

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
web, the app refuses a file of more than 50 MiB (`WebSettings.max_upload_size`), unless it runs with
`--local`. A Parquet file is compressed, so it can take much more memory than its size. Before you
give this app to the public, set this limit for your server's memory, or read the file in a process
with a memory limit.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Data explorer on the web](images/dataexplorer-web.png) | ![Data explorer on Qt](images/dataexplorer-qt.png) | ![Data explorer on Textual](images/dataexplorer-textual.png) |

It shows a [drop area](widgets/file-upload.md), a
[reusable task](user-guide/tasks.md#reusable-loading-tasks) that a new file replaces,
[metrics](widgets/showing-results.md#metric), [tabs](widgets/tabs-and-panes.md#tabs),
[a frame in a table](user-guide/dashboards.md#a-frame-in-a-table) with its
[colored columns](widgets/color-scales.md#colored-columns) and
[Export CSV](widgets/large-tables.md#cells-selection-copy-and-export), a
[histogram](widgets/charts.md#histograms), a [heatmap](widgets/pie-charts-and-heatmaps.md#heatmaps),
and [an option of its own](user-guide/main-view.md#command-line-options-of-your-own).

The [explorer's tests](../tests/test_dataexplorer.py) read a file with a missing value and a NaN
with Polars and with pandas, open the catalogue, and export the rows shown, without a browser.

## Earthquake analysis

[`earthquakes/analysis_app.py`](../src/examples/earthquakes/analysis_app.py) gives an app to an
analysis written in a notebook. The analysis is in a file of its own,
[`earthquakes/analysis.py`](../src/examples/earthquakes/analysis.py). Its functions take a
dataframe and parameters. They return a number, a fit, a dataframe, or a Matplotlib figure. The
file imports nothing from ComposeUI, and the app calls its functions as they are. The app has
243 lines, and the analysis 90.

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
3. Call the functions in a [task](user-guide/tasks.md#reusable-loading-tasks), so that the app
   stays responsive. Start it with
   [`start_latest`](user-guide/tasks.md#run-the-latest-call-only): when the user moves the
   slider, only the last value shows. Read the data once for every session with
   [`shared_data`](user-guide/shared-by-sessions.md#data-shared-by-the-sessions).
4. Show a figure in an [image](widgets/showing-results.md#image). Textual shows an image's
   description, unless the terminal can draw it. An image takes no click. When a figure needs one,
   draw its data in a [chart](widgets/charts.md). Here, the chart has a
   [log axis](widgets/chart-axes.md#axes), a
   [reference line](widgets/chart-axes.md#reference-lines), and
   [clicks](widgets/chart-interactions.md#clicks-on-a-chart).
5. Write the results in a [Markdown view](widgets/showing-results.md#markdown), and put them with
   the figures in a [download](widgets/download.md).

The [analysis tests](../tests/test_earthquakes_analysis.py) find a known b-value again, then click
on the chart, change the region, and open the report, without a window.

## Vélib' live

[`velib.py`](../src/examples/velib.py) follows the Vélib' bike-sharing stations of Paris as their
state changes. It reads the open data feed of Vélib' Métropole every minute, and shows the bikes
available, the empty and full stations, and the districts of Paris that lack bikes.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.velib
uv run --extra pyside6 python -m examples.velib --backend qt
uv run --extra tui python -m examples.velib --backend textual
```

From a directory with a copy of the script, run one of these commands. uv installs the dependencies
declared in the script, ComposeUI included. The script has 674 lines.

```bash
uv run velib.py
uv run --with "composeui[pyside6]" velib.py --backend qt
uv run --with "composeui[tui]" velib.py --backend textual
```

The app needs an internet connection: it reads the feed and the outlines of the districts. It has no
recorded data to run without the feed. It shows the time of Paris, which needs the time zones of the
`tzdata` package on Windows. uv installs it; without uv, run `pip install tzdata`. To serve the app
on the web alone, for example behind a reverse proxy, run this command:

```bash
uv run --extra web uvicorn examples.velib:create_app --factory
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Vélib' live on the web](images/velib-web.png) | ![Vélib' live on Qt](images/velib-qt.png) | ![Vélib' live on Textual](images/velib-textual.png) |

It shows:

- a [service](user-guide/shared-by-sessions.md#services-of-the-app) that reads the feed for every
  session, with a [repeating task](user-guide/tasks.md#repeat-a-task). Each session asks the
  service for the last reading every 15 seconds. The session changes its views only when the
  reading, the alarms or a read error change.
- [metrics](widgets/showing-results.md#metric) with their change since the previous reading.
  Fewer empty or full stations is better: their rise shows red.
- a [map](widgets/maps.md) of the stations in alarm, whose points change at each reading, beside a
  chart of the bikes available. A station's name shows on hover. A click on a station selects it,
  and opens the "Stations" tab: the map and the table there
  [share one selection](widgets/maps.md#select-points). Textual has no map: it leaves it out.
- the 20 districts of Paris as [areas](widgets/maps.md#areas-colored-by-value) of the same map,
  under the stations. Their color is their share of empty stations, without the stations closed for
  works. The service reads their outlines once, in GeoJSON, and colors them at each reading. When it
  can't read them, the map shows the stations alone, and the service tries again after the next
  reading. A click on a district opens the "Stations" tab, and filters its table to show the
  stations of this district. The map marks the district as long as the table shows it alone. A
  second click shows every station again. A station's code gives its district: a few stations stand
  just across the border. The stations of the suburbs have no district.
- two [tabs](widgets/tabs-and-panes.md#tabs). The "Alarms" tab shows in its badge
  the number of alarms that wait for the user.
- a table of alarms whose state shows in a badge
  ([How cells and headers look](widgets/tables.md#how-cells-and-headers-look)). An alarm
  is a warning, then critical after 15 minutes. A warning ends when its station is back, and
  its "Acknowledge" button is disabled. A critical alarm stays, even once its station is back,
  until the user acknowledges it with the button of its row
  ([Widgets in cells](widgets/table-cells.md#widgets-in-cells)). When its station alarms again
  before that, the new alarm is critical at once. The sessions share the alarms: an alarm
  acknowledged in a session shows so in the others. A station closed for works raises no alarm.
- a [large table](widgets/large-tables.md) of every station with its district, mechanical bikes,
  e-bikes and free docks. The user
  [filters it](widgets/large-tables.md#sorting-and-filtering-a-large-table) by name and by district.
  The stations selected in it show over time in a [chart](widgets/chart-axes.md#dates-and-times).
- a [most height](widgets/tables.md#a-table-of-records) on both tables: their rows scroll
  inside them, not the page.
- a history that the app keeps in memory: the last 1,440 readings, a day or two. It starts
  empty at each start of the app, as the feed has no history.
- a `create_app` function for a server, beside `run` for the three backends.

The web draws the table, the charts, the map's points and the colors of the districts again at each
reading. The page gets the outlines of the districts once. Empty and full stations are dots of the
same color: the map doesn't show which is which. A district's color counts the empty stations only.

Vélib' Métropole publishes the
[feed](https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole) under the
[Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). The City of Paris
publishes the
[outlines of the districts](https://opendata.paris.fr/explore/dataset/arrondissements/) under the
same license. The tests and the screenshots use a
[recording of the feed](../src/examples/velib-sample.json.gz) and a
[recording of the outlines](../src/examples/velib-districts.json.gz). Both stay under the ODbL
([notice](../src/examples/velib-sample-NOTICE.md)).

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
4. Compute the points in a [task](user-guide/tasks.md#reusable-loading-tasks), which
   [enables and disables](user-guide/tasks.md#disable-views-while-a-task-runs) the Run, Stop, and
   Continue buttons. The task writes the points to a
   [SQLite model](user-guide/sqlite-model.md) once a second, and the model's change signal
   updates the progress bar, the charts, the table, and the report.
5. Draw the curves with a [reference line](widgets/chart-axes.md#reference-lines), the grid as a
   [heatmap](widgets/pie-charts-and-heatmaps.md#heatmaps), and the draws as a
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
packages of the script's metadata, which has the `tui` extra. For Qt or the web, add the
backend's extra:

```bash
uv run monitor.py --case my-case
uv run --with "composeui[pyside6]" monitor.py --backend qt
uv run --with "composeui[web]" monitor.py --backend web
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![The heat sink solver on the web](images/heatsink_monitor-web.png) | ![The heat sink solver on Qt](images/heatsink_monitor-qt.png) | ![The heat sink solver on Textual](images/heatsink_monitor-textual.png) |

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
computation of many hours, use a tool that runs programs apart from the app, such as a scheduler or
[ComposeUI HPC](user-guide/remote-runs.md), a separate package.

The app shows how to:

1. [Run an external program](user-guide/threads.md#run-an-external-program) in a task, with its
   output in a [console](widgets/text-editor-and-console.md#console).
2. Read the residuals in the output, whose text can end in the middle of a line, and draw them on a
   [log axis](widgets/chart-axes.md#axes).
3. [Disable the form](user-guide/tasks.md#disable-views-while-a-task-runs) during a run, stop the
   run with a button, and
   [ask before the app quits](user-guide/tasks.md#ask-before-a-calculation-is-stopped) during a
   run, on Qt and Textual.
4. Pick [each path by its row's kind](widgets/table-cells.md#paths-by-the-rows-kind), within one
   folder.
5. Add a [command-line option](user-guide/main-view.md#command-line-options-of-your-own).
6. Say in a [notification](user-guide/main-view.md#notifications) why the case's input file can't
   be read.
7. Run one solver at a time when several sessions of a web server share the folder, with a
   [limit on the jobs](user-guide/threads.md#a-limit-on-the-jobs-that-run-at-once).

The [tests](../tests/test_heatsink_monitor.py) compare the curve and the result file with the model.
They stop a run, run again, and give the app a line of output in two parts.

## Heat sink results

[`heatsink/results.py`](../src/examples/heatsink/results.py) shows the temperature and the stress of
a heat sink in 3D, how the heat deforms it, and two heat sinks side by side. It needs the `vtk`
extra on every backend: VTK reads the files, and draws the mesh on Qt.

```bash
uv run python -m examples.heatsink.results   # qt; or --backend web, or textual: without the 3D view
```

Textual shows the sidebar, the camera buttons, which do nothing there, and the curve of a group.

For standalone use, copy `results.py` alone. uv installs the packages of the script's metadata, and
the script downloads the results that are not beside it:

```bash
uv run results.py   # qt; or --backend web
```

| Web | Qt |
| --- | --- |
| ![Fin 6 of both heat sinks, and the temperature along the height of the first one's, on the web](images/heatsink_results-web.png) | ![The temperatures of the heat sinks of 12 and 24 fins side by side, on one scale, on Qt](images/heatsink_results-qt.png) |

"Result" opens the heat sink of 12 fins or of 24 fins. "Open a VTU file" opens one of yours:
VTU is VTK's format for unstructured meshes, which ParaView reads and writes. Then:

- **Color by** colors the part by its groups, or by a field: the temperature, the displacement, its
  magnitude or one of its components, or the von Mises stress. The stress has its values on the
  corners of each cell, as a solver's field on the cells' nodes: at a point that two cells share,
  each cell shows its own value.
- **Group** shows one group in color, such as "Fin 6", among the other cells. When the field has its
  values on the points, a curve shows its mean at each height of the group. The heat source is in
  the middle of the base, so the fins in the middle are the hottest.
- **Other cells** shows the cells outside the group transparent, in grey, or hidden. **Cell edges**
  draws the edges.
- **Deformation scale** magnifies the displacement. Each point moves by less than 0.06 mm, and the
  part grows almost evenly. At a scale of 200 or more, the base bends a little, and the outer fins
  lean toward the middle.
- **Compare with** shows a heat sink of the list beside the first, with the same field, group and
  deformation scale, and the same colors for the same values. A group that the compared part
  lacks, such as fin 20 of the 12 fins, shows that part whole. When a turn, a pan or a zoom of one
  part ends, the other takes its camera. The curve stays that of the first part.
- **Palette**, **Spacing**, **Invert the colors** and **Color bands** change the colors of both
  parts. With "Logarithmic", both start from the lowest value over 0 of the two.
- **Front**, **Top** and **Iso** set the camera. **Save Image** saves what the view shows.

[`scripts/heat_sink_results.py`](../scripts/heat_sink_results.py) wrote the two results. The
temperature comes from the [heat sink study](#heat-sink-study)'s model, which is in 2D: the script
repeats the section along the depth, so the temperature doesn't change along the depth. The script
computes the displacement of a section that expands freely, with finite elements, and the stress at
the corners of each cell. VTK has no field on the cells' corners: the file holds the stress on the
cells, with a component per corner, and the app makes a field on the corners of it.

The app shows how to:

1. Read a file in a [task](user-guide/tasks.md#reusable-loading-tasks), and make a `Mesh` of it
   with [`Mesh.from_vtk`](widgets/meshes-from-other-libraries.md). A VTU file has no
   groups of cells: the app takes each array of integers on the cells that holds 0s and 1s as a
   group.
2. Color the mesh by a [field](widgets/meshes.md#fields), with its legend and its
   [color scale](widgets/color-scales.md), which the user chooses in a
   [`ColorScaleForm`](widgets/color-scales.md#let-the-user-choose-the-colors).
3. Show a [group](widgets/meshes.md#camera-groups-and-edges) in color, and the other cells
   transparent, in grey or hidden, with a [reactive method](user-guide/reactive-methods.md) that
   reads the sidebar.
4. Magnify the [deformation](widgets/meshes.md#deformation) with a slider.
5. Color the mesh by
   [values at the corners of each cell](widgets/meshes.md#values-at-the-corners-of-each-cell).
6. Set the camera to a [preset view](widgets/meshes.md#camera-groups-and-edges) with buttons, and
   save the [image of the view](widgets/meshes.md#the-image-of-the-view).
7. Show two meshes that [follow each other's camera](widgets/meshes.md#camera-groups-and-edges):
   `camera_changed` emits for the user's move only, so a camera that code sets in the other view
   doesn't emit it again.
8. Take the user's own file with a [file upload](widgets/file-upload.md), and show in
   place of the mesh why a file can't be read, with the task's `show_state`.

The [tests](../tests/test_heatsink_results.py) compare a fin's curve with the model, and its growth
with the expansion of its temperature. They check that the stress has a value per corner and is
zero at one temperature, and that the two parts share their colors and their camera. They also open
a user's file, and files that can't be read.

## Widget gallery

[`gallery.py`](../src/examples/gallery.py) shows every public view of ComposeUI, a page per family,
each view in a card above the code that makes it. Its views also make the screenshots of the
[widget catalog](widgets.md). The streets of its map need a network connection.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.gallery
uv run --extra pyside6 python -m examples.gallery --backend qt
uv run --extra tui python -m examples.gallery --backend textual
```

For standalone use, copy `gallery.py` alone. uv installs the packages of the script's metadata,
which has the `web` extra. For Qt or Textual, add the backend's
extra:

```bash
uv run gallery.py
uv run --with "composeui[pyside6]" gallery.py --backend qt
uv run --with "composeui[tui]" gallery.py --backend textual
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
5. Open each [dialog](widgets/dialogs.md) from a button, and show views
   built from records with a [list of views](widgets/tabs-and-panes.md#a-list-of-views).
6. Fill the window with menus, a toolbar, a ribbon, a sidebar of pages with badges, and status
   zones ([The main view](user-guide/main-view.md)).

The [tests](../tests/test_gallery.py) check that the gallery has a card for each public view, and
that each page shows its cards on each backend.

## Pipe catalogue

[`pipecatalogue.py`](../src/examples/pipecatalogue.py) is a catalog of pipes, kept in a
SQLite database. The user adds, filters, edits, and removes the pipes.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.pipecatalogue
uv run --extra pyside6 python -m examples.pipecatalogue --backend qt
uv run --extra tui python -m examples.pipecatalogue --backend textual
```

From a directory with a copy of the script, run one of these commands. uv installs the
dependencies declared in the script, ComposeUI included. The script has 623 lines.

```bash
uv run pipecatalogue.py
uv run --with "composeui[pyside6]" pipecatalogue.py --backend qt
uv run --with "composeui[tui]" pipecatalogue.py --backend textual
```

The catalogue starts empty: add the first pipe from the form in the sidebar. The screenshots show
four pipes added this way.

| Web | Qt | Textual |
| --- | --- | --- |
| ![The pipe catalogue on the web](images/pipecatalogue-web.png) | ![The pipe catalogue on Qt](images/pipecatalogue-qt.png) | ![The pipe catalogue on Textual](images/pipecatalogue-textual.png) |

It shows:

- a [SQLite model](user-guide/sqlite-model.md): the pipes are rows of the
  model's database, not view state. The database checks every pipe added or changed: a name,
  positive dimensions, and a wall thinner than the radius. A SQL view computes the mass of each pipe
  from its material.
- a [sidebar](widgets/organizing-the-window.md#sidebar) with a form that adds a pipe.
- a [list of views](widgets/tabs-and-panes.md#a-list-of-views): an
  [expander](widgets/basic-widgets.md#expander) per pipe, with its Edit and Delete buttons. A query
  filters the list by material, radius, and installation date.
- a [tree](widgets/basic-widgets.md#tree) of the pipes by material, beside the list, in
  [resizable panes](widgets/tabs-and-panes.md#resizable-panes). The materials are bold. A
  pipe has a done mark when its installation date is known, and a warning mark until then. When the
  user selects a pipe in the tree, its expander expands.
- a [form dialog](widgets/dialogs.md#form-dialogs) that edits a pipe. Its
  [Apply button](widgets/dialogs.md#buttons-and-checks-of-a-dialog) saves the
  pipe, says so in the dialog, and leaves the dialog open. The dialog checks that no other pipe has
  the name, and shows why the database refuses a pipe.
- a [date input](widgets/text-number-and-date-fields.md#date-input) for the installation date of
  a pipe.
- studies saved as a `.pipes` file with the views and the database. A study saved before
  pipes had an installation date gets the column, empty, when it opens, through a
  migration (`CatalogueDatabase.migrations`).

## Uber pickups

[`uberpickups.py`](../src/examples/uberpickups.py) explores the Uber pickups of September 2014
in New York City by hour, after Streamlit's tutorial.

From the repository root, select the extra for the backend you want to run.

```bash
uv run --extra web python -m examples.uberpickups
uv run --extra pyside6 python -m examples.uberpickups --backend qt
uv run --extra tui python -m examples.uberpickups --backend textual
```

From a directory with a copy of the script, run one of these commands. uv installs the
dependencies declared in the script, ComposeUI included. The script has 246 lines.

```bash
uv run uberpickups.py
uv run --with "composeui[pyside6]" uberpickups.py --backend qt
uv run --with "composeui[tui]" uberpickups.py --backend textual
```

The first session downloads the 1,028,136 pickups (a compressed CSV file of 7 MB), and the next
sessions of the same process read them from SQLite. A new process downloads them again.

These screenshots use made-up rows. The street map needs a network connection for its
tiles. Textual shows no map.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Uber pickups on the web](images/uberpickups-web.png) | ![Uber pickups on Qt](images/uberpickups-qt.png) | ![Uber pickups on Textual](images/uberpickups-textual.png) |

It shows:

- a [CSV URL](user-guide/csv-import.md#csv-urls) imported into a typed SQLite table, in a
  [database shared by every session](user-guide/sqlite-model.md#filled-once-read-only),
  read-only. Its `fill` downloads the CSV file once, as the first session starts: on the web,
  the other sessions wait for it, then read the same rows. A study keeps the hour, the check
  box, and the table's sort and filters, not the rows.
- a [loading task](user-guide/tasks.md#reusable-loading-tasks) that waits for the rows in
  a job (`ready`). `Task.show_state` shows its state in a status line: the count of rows read,
  or the error. It shows the chart and the map once the task has a result.
- [reactive methods](user-guide/reactive-methods.md) that give the table, the chart, and the
  map their data, with no callback. One shows the task's result in the chart. One follows the
  slider: it gives the table the rows of the hour, marks the hour on the chart, and starts the
  query of the map's hexagons. One shows the hexagons in the map. If the query fails, the map is
  empty, and a line above it shows the error.
- a [bar chart](widgets/charts.md#kinds-of-chart) of the pickups per hour, which counts
  all the rows. `cui.bar_chart` sets its hours. A
  vertical [reference line](widgets/chart-axes.md#reference-lines) marks the slider's hour.
  The counts do not change with the slider.
- a [sidebar](widgets/organizing-the-window.md#sidebar) of filters: a check box, and a
  [slider](widgets/text-number-and-date-fields.md#slider) of the hour, 11 at the start. The
  slider is a [form row](user-guide/forms.md#forms-and-their-fields) with its label, straight in the
  sidebar, without a form around it.
- a [map](widgets/maps.md) of the pickups of the slider's hour, on Qt and the web. Each
  [hexagon of 500 m](widgets/maps.md#points-counted-in-hexagons) takes its color from the count of
  its pickups, on a logarithmic scale. The example counts them once, by hour, after it reads the
  file. A move of the slider then reads the counts of the hour, in a task that
  [`start_latest`](user-guide/tasks.md#run-the-latest-call-only) starts: the map shows the
  pickups of the latest hour. The map opens on Manhattan.
- an [index](user-guide/csv-import.md#a-csv-table) on the hour of each row, so that a move of
  the slider reads only the rows of that hour.
- a `DashboardView`: a [wide main view](widgets/organizing-the-window.md#page-width)
  without pages. This one keeps the File menu, so that a study saves the hour.
- the raw data in a [large table](widgets/large-tables.md), with the rows of the slider's hour. Its
  [`SqliteSource`](widgets/large-tables.md#rows-in-sqlite) selects them with its own query. Its
  [filter bar](widgets/large-tables.md#sorting-and-filtering-a-large-table) filters them further,
  such as by base, and keeps its filters when the hour changes. `CheckBoxMixin.shows` shows the
  table only while the sidebar's check box is checked.
