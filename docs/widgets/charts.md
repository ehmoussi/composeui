# Charts

A `ChartView` plots results, for example a quantity against time or a swept dimension. Its
`series` is a list of `Series`. Each series is a layer of the chart: a line, dots, bars, or
the bins of a histogram, with its own `x` and `y` (as many of each) and a `name` for the
legend. The chart draws its series over the same axes. A NaN is a point that the chart does
not draw.

These sections cover the kinds of chart, colors, what each backend draws, and report images. The
axes (`Axis`, `y2`, dates) and `ReferenceLine` are in
[Chart axes and reference lines](chart-axes.md). The part shown, the toolbar, hidden series, and
clicks are in [Chart zoom, toolbar, and clicks](chart-interactions.md). A pie chart and a heatmap
have their page: [Pie charts and heatmaps](pie-charts-and-heatmaps.md).

```python
import composeui as cui

FLOWS = [1.0, 2.0, 3.0, 4.0]
DROPS = [0.9, 3.4, 7.2, 12.4]


@cui.define_view
class PipeMainView(cui.MainView):
    chart: cui.ChartView = cui.child(
        cui.ChartView,
        title="Pressure Drop",
        x=cui.Axis("Flow Rate", unit="L/s"),
        y=cui.Axis(unit="kPa"),
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.chart.series = [cui.Series.line("D = 50 mm", FLOWS, DROPS)]
```

In the short examples of this page, `chart` is a chart of your app, such as `self.chart` here.

As for the rows of a table, set a new `series` list to draw the chart again. A job that adds points
does the same. The [study](../user-guide/core-concepts.md#studies), which the File menu saves and
opens, saves the series. It also saves `reference_lines`, `categories`, and `hidden_series`, not the
axes or the layout (`bar_mode`, `horizontal`, `height`).

## Kinds of chart

Four functions make a series. Each series is of one kind, and each kind has its own class,
with the options of that kind only:

- `Series.line(name, x, y)` makes a `LineSeries`, which joins the points with a line, in the order
  that you give them. The x can decrease, for example for a circle or a hysteresis loop. Sort the
  points of another curve by x, such as measurements that arrive late. A NaN leaves a gap in the
  line. A point without a point next to it, such as one between two gaps, shows as a dot.
- `Series.scatter(name, x, y)` makes a `ScatterSeries`, which draws the points as dots, for
  example measurements over the curve of a model.
- `Series.bars(name, values)` makes a `BarSeries`, which draws a bar for each value.
- `Series.histogram(name, edges, heights)` makes a `HistogramSeries`, which draws a bar across
  each bin, from one edge to the next (see [Histograms](#histograms)).

`Series` is their base class. `ChartView.series` holds an `AnySeries`, one of the four classes.
Code that draws each kind in its own way uses `isinstance`, so that mypy knows the options of
each series. A series' `kind` (a `ChartKind`) also names its kind.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Grouped Shop and Online bars appear with a Target line](../images/guide/grouped-bars-web.png) | ![Grouped Shop and Online bars appear with a Target line, on Qt](../images/guide/grouped-bars-qt.png) | ![Grouped Shop and Online bars appear with a Target line, in a terminal](../images/guide/grouped-bars-textual.png) |

A chart can mix the kinds. The chart draws the bars and the bins first, then the lines and the
dots over them.

A chart with `categories` shows values per case. Its x axis shows the categories, and the x
of a series names a category by its index. `Series.bars` puts its values in the categories
in order. The bars of several series stand side by side in each category:

```python
import composeui as cui

orders: cui.ChartView = cui.child(
    cui.ChartView,
    title="Orders",
    y=cui.Axis(unit="k"),
    categories=["Jan", "Feb", "Mar"],
    series=[
        cui.Series.bars("Shop", [120, 140, 90]),
        cui.Series.bars("Online", [80, 95, 130]),
        cui.Series.line("Target", [0, 1, 2], [100, 110, 125]),
    ],
)
```

- **Bars at an x.** `Series.bars("People", [4, 6, 5], x=[10, 20, 40])` puts each bar at an x.
  With categories, the x is the index of a category: a category without an x has no bar.
  Without categories, the x is a value of the x axis. The bars then share the smallest step
  between two x.
- **Another kind for a series.** A `Series` does not change. Its `x` and `y` raise a
  `TypeError` on `append` and the like. To draw a series as another kind, make a new one
  with the function of that kind: `Series.scatter(series.name, series.x, series.y)`. To change
  an option of its kind, use `attrs.evolve`, such as `attrs.evolve(line, step=True)`.
- **Older studies.** Before, the chart held the kind. A study saved then opens with each
  series as the chart drew it.

### Stacked bars

`bar_mode` places the bars of the series at an x: `BarMode.GROUPED` (the default) beside each
other, and `BarMode.STACKED` on top of each other, for example the parts of a total:

```python
import composeui as cui

energy = cui.ChartView(
    categories=["Kitchen", "Bedroom", "Office"],
    bar_mode=cui.BarMode.STACKED,
    series=[
        cui.Series.bars("Heating", [120, 80, 95]),
        cui.Series.bars("Cooling", [30, 45], x=[0, 2]),
        cui.Series.bars("Solar", [-40, -20, -60]),
    ],
)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Heating and Cooling stack above zero and Solar extends below it](../images/guide/stacked-bars-web.png) | ![Heating and Cooling stack above zero and Solar extends below it, on Qt](../images/guide/stacked-bars-qt.png) | ![Heating and Cooling stack above zero and Solar extends below it, in a terminal](../images/guide/stacked-bars-textual.png) |

- **Each side of 0.** A value over 0 stacks up on the values over 0 before it, and a value
  under 0 stacks down. A gap adds nothing.
- **Each y axis.** The bars on `y2` make a stack of their own, beside the bars on `y`.
- **The values the user hovers** are each series' own, not the totals. The range of the axis
  takes the totals in.
- **Linear axes.** The bars stack on 0, which a log axis does not show: `ChartView` raises
  `ValueError` for a stacked chart with a log y axis.
- **Not saved.** `bar_mode` belongs to the code of the app, as the axes do.

`bar_chart`, from `composeui.core.dashboard`, gives a view field a chart of categories. It
takes the chart's `title` and `categories`, and optionally its axes (`x`, `y`) and its
`height`:

```python
import composeui as cui

energy: cui.ChartView = cui.bar_chart(
    "Energy", ["Kitchen", "Bedroom", "Office"], y=cui.Axis("Energy")
)
```

`series_of(frame, x, y)` from `composeui.core.dataframesource` makes a line of two columns of a
pandas, Polars, or PyArrow frame. It leaves out the rows missing a value, and keeps the order of the
others: sort the frame by x first when its rows are not in order. Its `name` is the y column's, or
the `name` that you give.

### Horizontal bars

`horizontal=True` lays the bars along the y axis, for example when the names of the categories
are long. The y axis is then at the bottom of the chart, and the x axis is down its left side,
with its first category at the top:

```python
import composeui as cui

languages = cui.ChartView(
    title="Developers",
    x=cui.Axis("Language"),
    y=cui.Axis("Developers", unit="k"),
    categories=["Python", "JavaScript", "TypeScript"],
    horizontal=True,
    series=[cui.Series.bars("2025", [520, 480, 310]), cui.Series.bars("2026", [580, 470, 360])],
    reference_lines=[cui.ReferenceLine(400, "Target")],
)
```

| Web | Qt | Textual |
| --- | --- | --- |
| ![Developer counts by language use horizontal bars and a target line](../images/guide/horizontal-bars-web.png) | ![Developer counts by language use horizontal bars and a target line, on Qt](../images/guide/horizontal-bars-qt.png) | ![Developer counts by language use horizontal bars and a target line, in a terminal](../images/guide/horizontal-bars-textual.png) |

- **The same axes.** `x` and `y` keep their meaning: only where the chart draws them changes.
  Set `horizontal` back to `False`, and the same series stand again.
- **Bars alone, on `y`.** A horizontal chart has bar series only, none on `y2`, and no time
  axis. `ChartView` raises `ValueError` for a line or dots, for a series or a reference line
  on `y2`, and for `Scale.TIME` on `x`.
- **Stacks and numbers.** The bars can stack (`bar_mode`). Without categories, each bar lies at
  its number on the x axis, the smallest at the top.
- **Reference lines.** A line at a y value is upright. A `vertical` line, at an x, lies across
  the chart.
- **Hover, clicks, and zoom.** Qt and the web show the values of the category at the
  pointer's height. `clicked` emits the x, then the y, as in a chart that stands. On the web,
  a drag down the side zooms the x axis.
- **Not saved.** `horizontal` belongs to the code of the app, as `bar_mode` does. A study
  checks its series against a new chart of the app: when that chart is horizontal, a study
  that saved a line in it doesn't open.

Qt, Textual, the web, and report images draw horizontal bars. A terminal has few rows: on
Textual, give a horizontal chart with many bars a `height`, or neighbouring bars cover each
other.

### Histograms

A histogram shows how values spread, for example the durations of trips.
`Series.histogram(name, edges, heights)` draws a bar across each bin, from one edge to the
next, on an x axis of numbers or of dates. Give at least two finite edges in increasing order,
and one height for each bin: one fewer than the edges. The bins can have different widths.

| Web | Qt | Textual |
| --- | --- | --- |
| ![Trip durations are grouped into intervals measured in minutes](../images/guide/histogram-web.png) | ![Trip durations are grouped into intervals measured in minutes, on Qt](../images/guide/histogram-qt.png) | ![Trip durations are grouped into intervals measured in minutes, in a terminal](../images/guide/histogram-textual.png) |

```python
import composeui as cui

minutes = [4, 12, 15, 18, 26, 33, 47, 52, 75]  # the samples, such as a table's column
edges = [0, 10, 20, 40, 80]
durations: cui.ChartView = cui.child(
    cui.ChartView,
    title="Trip Durations",
    x=cui.Axis("Duration", unit="min"),
    series=[cui.Series.histogram("Trips", edges, cui.histogram(minutes, edges))],
)
```

- **Several histograms.** By default, they overlay each other, and each one shows through the
  others, for example the durations before and after a change. With
  `bar_mode=BarMode.STACKED`, the histograms of a y axis stack bin by bin. They must have the
  same edges, else the chart raises `ValueError`. They stack apart from the bars of the chart.
- **On numbers only.** A chart with `categories` raises `ValueError` for a histogram. To
  compare the heights of several series side by side in each bin, use bars on categories
  named after the bins, such as "0–10 min".
- **Hover.** Qt and the web show the bin under the pointer, such as "20.00 – 40.00 min", and
  the height of each histogram in it.
- **On each backend.** Qt, Textual, the web, and report images draw histograms, also
  horizontal ones. A terminal can't show one histogram through another: Textual fills the
  first one and draws only the outline of the others.

`histogram` computes the heights of bins with the edges you give it. Give at least two finite
edges in increasing order.
A sample on an inner edge goes in the bin to its right. The final edge belongs to the last
bin. The calculation skips NaNs and samples outside the edges.

```python
import composeui as cui

samples = [0, 1, 1, 3]
edges = [0, 1, 3]
counts = cui.histogram(samples, edges)  # (1, 3)
percentages = cui.histogram(samples, edges, mode=cui.HistogramMode.PERCENT)  # (25.0, 75.0)
densities = cui.histogram(samples, edges, mode=cui.HistogramMode.DENSITY)  # (0.25, 0.375)
```

`PERCENT` gives each bin's share of the samples inside the edges, as a percentage.
`DENSITY` divides that share, as a fraction, by the bin width. With samples inside the edges,
the sum of the bin areas is 1 apart from floating-point rounding. A positive density outside
the range of finite floats raises `ValueError`. With no samples inside the edges, all bin
heights are zero.

`histogram` counts a NumPy array, or a pandas or Polars series, without a Python loop: give it
a column of a pandas or Polars frame as it is, not as a list. NumPy counts when it is
installed, else the series' library does. The heights are those of the samples' exact values,
also when float64 can't hold a sample exactly, such as an integer past `2**53`. A null in a
series raises `TypeError`, as `None` in a list does: drop the nulls first. pandas keeps a
missing float as NaN, which `histogram` skips.

## Colors, fill, steps, and height

The view holds data and labels. Each backend draws the series in the same eight colors, in order,
each stepped for the light or the dark theme, and told apart with color blindness too. Past the
eighth series, the colors come around again, dashed, unless a line has a style of its own. A
terminal has no dashes: Textual draws these lines in larger dots (`•`), except one whose style is
`SOLID`. The legend shows each line as the plot draws it. A series of dots has no dashes
either. Past the eighth series, Qt and the web draw it in triangles, and Textual in larger dots,
in the plot and in the legend.

The theme gives the rest: the text, the grid and the background. A `Theme` changes no series'
color, as its colors name roles such as an error, not series. On the web, the chart has a frame of
its own: a hairline around its title, plot and legend. These are the exceptions:

- **A color of its own.** A series can have a `color` (`"#rrggbb"`), the same in every theme, for
  example the color of a logo.
- **Fill.** On a line, `fill=True` fills the area between the line of the series and 0, in the color
  of the line. With `fill`, set `fill_color` (`"#rrggbb"`) to give the area its own color, for
  example a pale area under a strong line. This color is the same in every theme. The area under a
  closed curve goes down to 0 too: it is not the inside of the curve alone. A log y axis does not
  show 0: the area goes down to the bottom of the plot.
- **Line style.** A line with `style` (a `LineStyle`) is drawn `DASHED`, `DOTTED`, `DASH_DOT`
  or `SOLID`, for example a forecast dashed after the measured values:
  `Series.line("Forecast", days, values, style=LineStyle.DASHED)`. The default, `None`, leaves
  the style to the backend. A terminal has no dashes: on Textual, a style matters only past the
  eighth series, where `SOLID` keeps the fine dots. A report image draws a line without a style in
  the pattern of its place in the chart.
- **Steps.** A line with `step=True` holds each value until its next point, for example the number
  of jobs running over time. When the y of the next point is NaN, the line holds the value up to
  the x of that point, where the gap starts. So a point between two gaps shows as a segment, not
  as a dot. With `fill`, the line draws a step area. When the user hovers over the series, the
  chart shows the value held at the cursor.
  The chart of [`src/examples/gallery.py`](../../src/examples/gallery.py) draws its "Heating" line
  this way: see the screenshots under [What each backend draws](#what-each-backend-draws).

`height` sets the height of the chart on screen, in pixels, for example to keep the proportions of a
shape. A terminal row is about 16 pixels. `None`, the default, leaves the height to the backend. On
Qt, the [toolbar](chart-interactions.md#the-toolbar) adds its own height, 29 pixels.

## What each backend draws

- **Qt** draws the chart with [pyqtgraph](https://www.pyqtgraph.org/) (in the `pyside6` extra). A
  drag moves what the chart shows, or zooms, as the [toolbar](chart-interactions.md#the-toolbar)
  says. The wheel zooms. A double click, or "View All" in the context menu, shows all the data
  again. When the user hovers over the chart, it shows the value of each series at the cursor. When
  points of a series have the same x, it shows the point nearest to the cursor, and in a stack the
  bar under the cursor. When a line passes the x several times, it shows the value of the part
  nearest to the cursor. Qt thins a long line, of more than about 8 points per pixel, to the points
  that give it its shape there, again at each zoom. A gap of such a line narrower than a pixel does
  not show until the user zooms in: when the gaps are too many to show, the line crosses them.
- **The web** draws the chart with [uPlot](https://github.com/leeoniya/uPlot). The page loads uPlot
  once it shows a chart. A drag zooms, or moves what the chart shows, as the
  [toolbar](chart-interactions.md#the-toolbar) says. A double click zooms back out. The legend shows
  the values at the cursor. When points of a series have the same x, it shows the point nearest to
  the cursor, and in a stack the bar under the cursor. When a line passes the x several times, it
  shows the value of the part nearest to the cursor. Before the server sends a line of more than
  4,000 points whose x only increase or only decrease, it thins the line to the extremes of each
  bucket of its points, and keeps the widest gap within each bucket and those at its ends. It always
  sends the first and the last points of the line. A zoom does not bring back the points and the
  gaps left out. The server sends all the points of a line whose x turn back, such as a spiral. A
  gap narrower than a pixel does not show.
- **Textual** draws the chart with `textual-plotext` (in the `tui` extra). The user cannot zoom or
  hover, but the chart shows the [region](chart-interactions.md#the-part-shown) that the app sets.
  Its legend names the bars before the lines and the dots.

Only lines are thinned, on the web those whose x do not turn back. Every backend draws all the dots
and bars that its axes can show, and the dots can come in any order of x. Many dots take time and
memory. On the web, 20,000 dots make a page of about 0.8 MB, and 100,000 dots a page of about 4 MB,
which a browser takes about half a second to show. The points of a line whose x turn back take as
much room in the page. To send fewer points, give fewer, for example one in three:
`Series.scatter("Runs", x[::3], y[::3])`.

| Web | Qt | Textual |
| --- | --- | --- |
| ![A chart of room temperatures, its Heating line in steps, in the browser](../images/widgets/ChartView-web.png) | ![The same chart on Qt](../images/widgets/ChartView-qt.png) | ![The same chart in a terminal](../images/widgets/ChartView-textual.png) |

A new `series` list keeps the user's zoom, and the series that the user hid (see
[Hide series](chart-interactions.md#hide-series)). On the web, when only the points change, for
example when a job adds the next point of a residual, the page updates the chart without drawing it
again. Stacked bars and stacked histograms are the exception: a change of their points draws the
chart again. So do a histogram's bins that end elsewhere.

On the web, the server also sends only what changes in the points. This needs nothing in the app:
give the chart its new `series` list, with all the points. The server sends only:

- the points added after the others by their x, such as the next residual of a solver;
- the points that a moving window adds, such as the last hour of a sensor;
- the values that change, such as those that a parameter study computes in any order. Give the
  study's series all its x from the start, and `math.nan` for each y that is not known yet.

The server sends all the points again when more than about half of them change, when a series is
added or removed, and at the first change of a chart. So it does for a line of more than 4,000
points that loses its first ones, and from time to time as such a line grows. A dot added between
the others by its x, not after the last one, can also send most of the dots again.

To show the points more often than about 3 times per second, see
[Show a run sooner on the web](../user-guide/tasks.md#show-a-run-sooner-on-the-web).

[`src/examples/heatsink/study.py`](../../src/examples/heatsink/study.py) plots the highest
temperature of a heat sink against one of its inputs, a curve for each value of another, and its
limit as a reference line (`uv run python -m examples.heatsink.study --backend qt`, or `textual`,
or `web`).

## Report images

A chart on screen follows its window and its theme. The figure of a report has the size and
fonts of the page, and a light background. `composeui.core.chartimage` draws such a figure
from the data of the chart with Matplotlib (the `report` extra), for a `ChartView` or a
[`HeatmapView`](pie-charts-and-heatmaps.md#heatmaps). The figure is the same
whatever the backend, and needs no UI, for example in a batch run that writes the figures of
a report:

```python
from pathlib import Path

import composeui as cui

cui.save_chart_image(chart, Path("drop.pdf"), cui.ImageOptions(width_mm=80, font_size=8))
figure = cui.chart_figure(chart)  # a Matplotlib `Figure`, to annotate before saving it
```

- The suffix of the file picks the format. PDF, SVG, and EPS keep their text as text. PNG is
  drawn at `dpi`.
- `x_range` and `y_range` show a region of the data.
- A [`PieChartView`](pie-charts-and-heatmaps.md#pie-charts) saves the same way. Its figure shows all
  its slices, with their hatches, so that a page printed in black and white tells them apart. A pie
  has no zoom: the ranges do not change it.

Each backend offers this as Save Image. Its text is translated like the other built-in text.

- **Qt** offers it in the [toolbar](chart-interactions.md#the-toolbar) and in the context menu of
  the chart, at the region shown.
- **The web** offers it in the toolbar, with a format to pick, at the user's zoom.
- **Textual** offers it with the `s` key on a chart or a heatmap.

Without the `report` extra, Qt has no Save Image, in the toolbar or in the context menu. The web
page draws a PNG of the chart itself. A pie chart then has no Save Image on any backend, nor a
toolbar on Qt, and a heatmap no image.

On Qt, the context menu of a chart or a heatmap also has the Export of pyqtgraph, with or without
the extra. With PySide 6.11 or later, the SVG export of pyqtgraph 0.14.0 fails and writes no file.
Save Image, which needs the extra, writes SVG files without pyqtgraph.

## More about charts

These pages hold the sections that were on this page:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- [Chart axes and reference lines](chart-axes.md)
  - <a id="axes" name="axes"></a>
    [Axes](chart-axes.md#axes)
  - <a id="axis-bounds" name="axis-bounds"></a>
    [Axis bounds](chart-axes.md#axis-bounds)
  - <a id="dates-and-times" name="dates-and-times"></a>
    [Dates and times](chart-axes.md#dates-and-times)
  - <a id="a-second-y-axis" name="a-second-y-axis"></a>
    [A second y axis](chart-axes.md#a-second-y-axis)
  - <a id="reference-lines" name="reference-lines"></a>
    [Reference lines](chart-axes.md#reference-lines)
- [Chart zoom, toolbar, and clicks](chart-interactions.md)
  - <a id="the-part-shown" name="the-part-shown"></a>
    [The part shown](chart-interactions.md#the-part-shown)
  - <a id="the-toolbar" name="the-toolbar"></a>
    [The toolbar](chart-interactions.md#the-toolbar)
  - <a id="hide-series" name="hide-series"></a>
    [Hide series](chart-interactions.md#hide-series)
  - <a id="clicks-on-a-chart" name="clicks-on-a-chart"></a>
    [Clicks on a chart](chart-interactions.md#clicks-on-a-chart)
  - <a id="select-an-x-range" name="select-an-x-range"></a>
    [Select an x range](chart-interactions.md#select-an-x-range)
- [Pie charts and heatmaps](pie-charts-and-heatmaps.md)
  - <a id="pie-charts" name="pie-charts"></a>
    [Pie charts](pie-charts-and-heatmaps.md#pie-charts)
  - <a id="heatmaps" name="heatmaps"></a>
    [Heatmaps](pie-charts-and-heatmaps.md#heatmaps)
