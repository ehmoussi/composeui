# Charts

A `ChartView` plots results, for example a quantity against time or a swept dimension. Its
`series` is a list of `Series`. Each series is a layer of the chart: a line, dots, bars, or
the bins of a histogram, with its own `x` and `y` (as many of each) and a `name` for the
legend. The chart draws its series over the same axes. A NaN is a point that the chart does
not draw.

These sections cover the kinds of chart, axes and reference lines, colors, what each backend
draws, the part shown, the toolbar, hidden series, clicks, pie charts, heatmaps, and report
images.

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

- `Series.line(name, x, y)` makes a `LineSeries`, which joins the points with a line. A NaN
  leaves a gap in the line.
- `Series.scatter(name, x, y)` makes a `ScatterSeries`, which draws the points as dots, for
  example measurements over the curve of a model.
- `Series.bars(name, values)` makes a `BarSeries`, which draws a bar for each value.
- `Series.histogram(name, edges, heights)` makes a `HistogramSeries`, which draws a bar across
  each bin, from one edge to the next (see [Histograms](#histograms)).

`Series` is their base class. `ChartView.series` holds an `AnySeries`, one of the four classes.
Code that draws each kind in its own way uses `isinstance`, so that mypy knows the options of
each series. A series' `kind` (a `ChartKind`) also names its kind.

![Grouped Shop and Online bars appear with a Target line](../images/guide/grouped-bars-web.png)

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

![Heating and Cooling stack above zero and Solar extends below it](../images/guide/stacked-bars-web.png)

- **Each side of 0.** A value over 0 stacks up on the values over 0 before it, and a value
  under 0 stacks down. A gap adds nothing.
- **Each y axis.** The bars on `y2` make a stack of their own, beside the bars on `y`.
- **The values the user hovers** are each series' own, not the totals. The range of the axis
  takes the totals in.
- **Linear axes.** The bars stack on 0, which a log axis does not show: `ChartView` raises
  `ValueError` for a stacked chart with a log y axis.
- **Not saved.** `bar_mode` belongs to the code of the app, as the axes do.

Textual's legend names the series of a stack from its top.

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
pandas, Polars, or PyArrow frame. It leaves out the rows missing a value. Its `name` is the y
column's, or the `name` that you give.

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

![Developer counts by language use horizontal bars and a target line](../images/guide/horizontal-bars-web.png)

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

![Trip durations are grouped into intervals measured in minutes](../images/guide/histogram-web.png)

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

## Axes

The `x` and `y` of the chart are its axes. Each one is an `Axis`: a title, a `unit`, and a
`scale`. `Axis("Time", unit="s")` shows the label "Time (s)", and the chart shows the unit
with the values that the user hovers over.

An `Axis` does not change. To change an axis, set a new one:

```python
import attrs

import composeui as cui

chart.y = attrs.evolve(chart.y, scale=cui.Scale.LOG)
```

The axes belong to the code of the app, as a title does. The study does not save them, and
`tr` translates their titles.

`Scale.LOG` makes an axis a log axis. A log axis leaves out what it cannot show: the chart
does not draw a point at an x of 0 or less, and a y of 0 or less leaves a gap. An x axis that
shows categories or bars stays linear.

### Axis bounds

The range of an axis fits the data. `minimum` and `maximum` set its ends instead, for
example a load that is never negative, or a percentage:

```python
import composeui as cui

chart.y = cui.Axis("Load", unit="kN", minimum=0)
```

- **One end or both.** With `minimum` alone, the axis starts there, and its top still fits
  the data.
- **The bounds win.** They take the place of what else sets the range: the data, a reference
  line past the data, or bars that stand on 0. The chart does not draw a reference line past
  the bounds.
- **The user's zoom.** The user can still zoom past the bounds on Qt and the web. Back out
  (a double click), the axis shows its bounds again. When the app sets new bounds, the axis
  shows them over the user's zoom (see [The part shown](#the-part-shown)).
- **Checked when made.** `minimum` must be below `maximum`, and the bounds of a log axis
  above 0, else `Axis` raises `ValueError`.
- **Not on categories.** An x axis that shows categories keeps their range.

### Dates and times

`Scale.TIME` makes the x axis show dates and times, for example visits per day:

```python
import datetime

import composeui as cui

days = [datetime.date(2026, 11, day) for day in range(1, 8)]
visits = cui.ChartView(
    title="Visits",
    x=cui.Axis("Day", scale=cui.Scale.TIME),
    series=[cui.Series.bars("Visits", [5, 8, 6, 9, 12, 4, 3], x=days)],
)
```

- **Dates or times.** A series' x, a vertical reference line's value, and an axis' bounds take a
  `datetime.date` (its midnight) or a `datetime.datetime`. The chart holds them as seconds
  since 1970 in UTC, so `Series.x` and `clicked` give seconds.
- **In UTC, as written.** A `datetime` without a time zone shows as it was written, on every
  backend and in every browser. One with a time zone shows at its instant, in UTC.
- **As precise as the data.** The values the user hovers show the date alone when every x is a
  date, else with hours and minutes, and seconds when some have them.
- **The x axis only.** `y` and `y2` cannot be time axes: `ChartView` raises `ValueError`. An x
  axis that shows categories shows them, not times.

Qt shows a time axis with pyqtgraph's `DateAxisItem`, the web with uPlot's time scale, and
report images with matplotlib's dates. Textual places its ticks at round times, as many as fit
the chart's width.

### A second y axis

`y2` is a second y axis, at the right of the chart. It shows the values of another quantity
than `y`, for example a revenue over the units sold. A series or a horizontal reference line
with `on_y2=True` is on it:

```python
import composeui as cui

sales: cui.ChartView = cui.child(
    cui.ChartView,
    title="Sales",
    x=cui.Axis("Month"),
    y=cui.Axis("Units"),
    y2=cui.Axis("Revenue", unit="k€", scale=cui.Scale.LOG),
    series=[
        cui.Series.bars("Units", [120, 150, 90], x=[1, 2, 3]),
        cui.Series.line("Revenue", [1, 2, 3], [3.2, 41, 12], on_y2=True),
    ],
    reference_lines=[cui.ReferenceLine(200, "Target", on_y2=True)],
)
```

![Units sold use the left axis and revenue uses the logarithmic right axis](../images/guide/dual-axis-web.png)

- **Shown when used.** The chart shows the second axis only when a series or a horizontal
  reference line is on it. A vertical line stands at an x, so `on_y2` has no effect on it.
- **Its own unit and scale.** Each axis has its own range. The hovered value of a series shows
  the unit of its own axis. A log `y2` leaves out the values of its series that it cannot
  show, as a log `y` does.
- **The grid of `y`.** Only the first y axis draws grid lines.
- **What the study saves.** The study saves `on_y2` with the series. As for the other axes, it
  does not save `y2`.

On Qt, when the mouse zooms or pans the first y axis, the second one follows in proportion:
both show the same part of the plot. When the first axis fits its data again, for example
after a double click, the second fits its own. On the web, a drag that zooms the first y axis
zooms the second one to the same part of the plot. A drag flat along x zooms x alone, and each y
axis fits what it shows. Textual shows the second axis at the right of the plot. A report image puts
its legend beside the plot, because the legend can cover what either axis draws.

## Reference lines

`reference_lines` draws lines across the chart at values. Each line is a `ReferenceLine`:

- A horizontal line at a y, for example a capacity.
- With `vertical=True`, a vertical line at an x, for example now. On a chart with
  categories, the x is the index of a category.

![The pipe chart shows the pump pressure as a line across the curves](../images/pipechart-qt.png)

```python
import composeui as cui

chart.reference_lines = [
    cui.ReferenceLine(40, "Max: 40", style=cui.LineStyle.SOLID),
    cui.ReferenceLine(now, "Now", vertical=True),  # `now` is an x, such as a `datetime`
]
```

- Its `label` ("Max: 40") shows beside the line, not in the legend.
- Its `color` (`"#rrggbb"`) defaults to the color of the theme's text.
- Its `style` (`LineStyle`) defaults to `DASHED`. The other styles are `SOLID`, `DOTTED`,
  and `DASH_DOT`.

The range of the chart includes the lines, so a line past the data still shows. On a log
axis, the chart does not draw a line at 0 or less. Textual draws each line solid, because a
terminal has no dashes.

## Colors, fill, steps, and height

The view holds data and labels. Each backend draws the series in the same eight colors, in order,
each stepped for the light or the dark theme, and told apart with color blindness too. Past the
eighth series, the colors come around again, dashed, unless a line has a style of its own. The
theme gives the rest: the text, the grid
and the background. A `Theme` changes no series' color, as its colors name roles such as an
error, not series. On the web, the chart has a frame of its own: a hairline around its title,
plot and legend. These are the exceptions:

- **A color of its own.** A series can have a `color` (`"#rrggbb"`), the same in every theme, for
  example the color of a logo.
- **Fill.** On a line, `fill=True` fills the area between the line of the series and 0, in the color
  of the line. With `fill`, set `fill_color` (`"#rrggbb"`) to give the area its own color, for
  example a pale area under a strong line. This color is the same in every theme.
- **Line style.** A line with `style` (a `LineStyle`) is drawn `DASHED`, `DOTTED`, `DASH_DOT`
  or `SOLID`, for example a forecast dashed after the measured values:
  `Series.line("Forecast", days, values, style=LineStyle.DASHED)`. The default, `None`, leaves
  the style to the backend. Textual draws each line solid, because a terminal has no dashes. A
  report image draws a line without a style in the pattern of its place in the chart.
- **Steps.** A line with `step=True` holds each value until its next point, for example the number
  of jobs running over time. With `fill`, it draws a step area. When the user hovers over the
  series, the chart shows the value held at the cursor.
  [`src/examples/taskview.py`](../../src/examples/taskview.py) charts its running tasks this way.

![The task view draws steps for the number of tasks running](../images/taskview-web.png)

`height` sets the height of the chart on screen, in pixels, for example to keep the
proportions of a shape. A terminal row is about 16 pixels. `None`, the default, leaves the
height to the backend. On Qt, the [toolbar](#the-toolbar) adds its own height, 29 pixels.

## What each backend draws

- **Qt** draws the chart with [pyqtgraph](https://www.pyqtgraph.org/) (in the `pyside6` extra).
  A drag moves what the chart shows, or zooms, as the [toolbar](#the-toolbar) says. The wheel
  zooms. A double click, or "View All" in the context menu, shows all the data again. When the
  user hovers over the chart, it shows the value of each series at the cursor.
- **The web** draws the chart with [uPlot](https://github.com/leeoniya/uPlot). The page loads
  uPlot once it shows a chart. A drag zooms, or moves what the chart shows, as the
  [toolbar](#the-toolbar) says. A double click zooms back out. The legend shows the
  values at the cursor. Before the server sends a long series, it thins the series to the
  extremes of each bucket of its points.
- **Textual** draws the chart with `textual-plotext` (in the `tui` extra). The user cannot zoom or
  hover, but the chart shows the [region](#the-part-shown) that the app sets.
  Its legend names the bars before the lines and the dots.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The chart draws a line through the measured temperatures](../images/widgets/ChartView-qt.png) | ![The same temperatures are plotted in a terminal](../images/widgets/ChartView-textual.png) | ![The same temperatures are plotted on a browser grid](../images/widgets/ChartView-web.png) |

A new `series` list keeps the user's zoom, and the series that the user hid (see
[Hide series](#hide-series)). On the web, when only the points change, for example when a job adds
the next point of a residual, the page updates the chart without drawing it again. Stacked bars and
histograms are the exception: a change of their points draws the chart again.

[`src/examples/pipechart.py`](../../src/examples/pipechart.py) plots the pressure drop of a
pipe against its flow rate, with measurements over it, and the pressure of the pump as a
reference line (`uv run python -m examples.pipechart --backend qt`, or `textual`, or `web`).

## The part shown

`region` is the part of a chart that shows: a `ChartRegion`, with a range for `x` and one for
`y`. The app reads it to know where the user zoomed, and sets it to zoom by code:

```python
import composeui as cui

chart.region = cui.ChartRegion(x=(10, 20))  # y fits its data
chart.region = None  # all the data again
```

`region_changed` tells that the user changed it, for example to show the same part on another
chart:

```python
import composeui as cui

pressure = cui.ChartView(series=[cui.Series.line("Pressure", [0, 10, 20], [1.0, 1.4, 1.2])])
temperature = cui.ChartView(series=[cui.Series.line("Temperature", [0, 10, 20], [20, 35, 31])])


def follow_pressure() -> None:
    temperature.region = pressure.region


pressure.region_changed.connect(follow_pressure)

pressure.region = cui.ChartRegion(x=(5.0, 15.0))
pressure.region_changed.emit()  # as when the user zooms
print(temperature.region.x)  # (5.0, 15.0)
```

- **The values of the axes.** Each range goes from its lower value to its higher one, and else
  raises `ValueError`. A range can be dates on a time axis. With categories, it is
  positions: 0 is the middle of the first category. A range left `None` fits the data. A log
  axis cannot show a range that starts at 0 or less, and fits its data.
- **The second y axis.** It has no range of its own: `y2` follows `y` in proportion.
- **The user's changes only.** `region_changed` is emitted once for each zoom or move, when it
  ends, and once when the user goes back to all the data. It is not emitted when the app sets
  `region`.
- **The last one wins.** A region that the app sets takes the place of the user's, also when it
  is the region that the app set before.
- **What clears it.** New points, colors or titles keep the region. New bounds or another scale
  of an axis clear the range of that axis. A change of `horizontal` clears both ranges.
- **Not saved in a study.** The region is where the user is, not data: it comes back with the
  session, after the page reloads or the code changes.

A `HeatmapView` has the same `region`, with the two ranges in the values of its labels when they
are numbers. A `grid` with other cells clears it. Qt and the web show the region, and Textual shows
it on a `ChartView` only.

## The toolbar

On Qt and the web, a `ChartView` and a `HeatmapView` have a row of buttons over them. Each one is
an icon, named by its tooltip:

- **Zoom.** A drag zooms into what the mouse crosses. Flat along an axis, it zooms that axis.
  Diagonal, it zooms into a rectangle.
- **Pan.** A drag moves what the chart shows.
- **Reset View.** It shows all the data again, as a double click does. It is enabled only when the
  chart shows a part of the data.
- **Save Image.** It saves the chart as a [report image](#report-images).

`drag_mode` is what a drag does: `DragMode.ZOOM` or `DragMode.PAN`. The buttons change it, and so
can the app. The default, `None`, leaves it to the backend: a drag moves what a chart shows on Qt,
and zooms on the web. A click, and Shift with a drag, act the same in both modes. A
study does not save `drag_mode`. It comes back with the session, as `region` does.

Set `show_toolbar=False` to hide the buttons, for example for buttons of the app's own:

```python
import composeui as cui


@cui.define_view
class FlowMainView(cui.MainView):
    flow: cui.ChartView = cui.child(
        cui.ChartView, title="Flow", show_toolbar=False, drag_mode=cui.DragMode.ZOOM
    )
    show_all: cui.ButtonView = cui.child(cui.ButtonView, text="Show all")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.show_all.clicked.connect(self.reset)

    def reset(self) -> None:
        self.flow.region = None
```

Without its toolbar, a chart still zooms with the mouse, and Qt keeps its context menu. The button
of [`can_enlarge`](../user-guide/laying-out-views.md#enlarge-a-view) also stays. `zoom_text`,
`pan_text`, `reset_text` and `save_image_text` are the names of the buttons, which are translated.

A `PieChartView` has Save Image alone in its toolbar. Textual has no toolbar: the `s` key saves
the image.

## Hide series

On Qt and the web, a click on the mark of a series in the legend hides the series, and a second
click shows it. On the web, a click on its name does the same, and a click with Ctrl held shows
that series alone, or all of them again. The legend of a disabled chart takes no click. A terminal
has no legend to click: on Textual, only the app hides a series.

`hidden_series` lists the hidden series, for the user and for the app. `series_toggled` emits the
series that the user hid (`True`) or showed (`False`). It does not emit when the app sets
`hidden_series`:

```python
import composeui as cui

gain = cui.ChartView(title="Gain")  # in a view: `gain: ChartView = child(ChartView, title="Gain")`
time = 1.5
gain.series = [
    cui.Series.line(f"TE (t = {time} s)", [0, 30, 60], [12, 9, 2], key="TE"),
    cui.Series.line(f"TM (t = {time} s)", [0, 30, 60], [12, 7, 1], key="TM"),
]
gain.hidden_series = ["TM"]
gain.series_toggled.connect(lambda key, is_hidden: print(key, is_hidden))
```

- **Keys.** `hidden_series` and `series_toggled` name a series by its `key`, which is its `name`
  unless you give one. Give a key to a series whose name changes, for example with a value or with
  the language: the series then stays hidden under its new name. Series of the same key are
  hidden together. `attrs.evolve` keeps the key: give a new one to a copy that is another series.
- **New series.** The same keys stay hidden in a new `series` list, in any order. A key of no
  series stays in `hidden_series`: a series that comes back with it is still hidden.
- **The other series do not move.** A hidden series keeps its color, its place in a group of bars,
  and its part of a stack, which shows as a gap.
- **The study** saves `hidden_series`, so a chart opens as the user left it.
- **Save Image** and `chart_figure` leave the hidden series out (see
  [Report images](#report-images)).

## Clicks on a chart

A click on the chart emits its point from `clicked`, in the values of the axes (`x`, then
`y`). Clicks work in Qt and on the web. On the web, a drag zooms instead: when the pointer
moves more than 3 pixels during a click, the click is a drag. A terminal has no pointer to
click with.

[`src/examples/batman.py`](../../src/examples/batman.py) draws the Batman logo, in its own
yellow and black, and says whether a click was on the bat
(`uv run python -m examples.batman --backend web`, or `qt`).

## Select an x range

On Qt and the web, hold Shift and drag with the left mouse button across a `ChartView`.
A band shows the selected range. Release the button to emit `range_selected` once.
The chart keeps its zoom. Textual does not support this gesture.

The signal gives two floats in the units of the x axis, lower value first, even on a log axis.
For example, use the two times to filter a table of measurements. The limits can fall between
points. For categories, the values are positions along the category axis. With horizontal bars,
drag vertically along that axis. A drag of 3 pixels or less along the x axis emits no range,
and a Shift-click does not emit `clicked`.

## Pie charts

A `PieChartView` shows the parts of a total, for example the expenses of a budget by
category. Its `slices` is a list of `Slice`, each with a `name` for the legend and a `value`.
The angle of a slice is its part of the total. The slices go clockwise from the top, in their
order.

| Qt | Textual | Web |
| --- | --- | --- |
| ![A donut chart splits expenses into rent, food, and transport](../images/guide/pie-qt.png) | ![The terminal shows shares of rent, food, and transport](../images/guide/pie-textual.png) | ![An Expenses donut chart and legend show the three shares](../images/guide/pie-web.png) |

```python
import composeui as cui

expenses: cui.PieChartView = cui.child(
    cui.PieChartView,
    title="Expenses",
    slices=[cui.Slice("Rent", 500), cui.Slice("Food", 250), cui.Slice("Transport", 100)],
    max_slices=6,
    hole=0.5,
)
```

- **The rest.** Past `max_slices`, the smallest slices go together in one slice, last, named
  `other_text` ("Other" by default, translated). `None`, the default, draws every slice.
- **A donut chart.** `hole` is the radius of a hole in the middle, as a part of the radius of
  the pie: from 0, no hole, to less than 1.
- **Values not drawn.** A slice whose value is NaN, 0, negative, or infinite is not drawn, so
  that the values of a job never make the chart fail.
- **The legend.** It names each slice with its value and its share, for example "Rent: 500
  (59%)". A value that is a whole number shows without decimals.
- **Its toolbar.** It has Save Image alone, and `show_toolbar=False` hides it (see
  [The toolbar](#the-toolbar)).
- **Colors.** Each backend colors the slices in the order of the series' colors, as a chart's,
  and the rest in gray. A slice with a `color` of its own, as `#rrggbb`, has that color in every
  theme.
- **What a study saves.** The study saves `slices`. `title` is a text of the app, and
  `max_slices`, `hole`, and `height` are the app's layout, as for a chart.

Set a new `slices` list to draw the chart again, for example when a filter changes the total.
`height` sets its height on screen, in pixels, as for a chart.

Each backend draws the pie and its legend beside it:

- **Qt** paints the slices. When the user hovers over a slice, a tooltip shows its value and
  its share.
- **The web** draws the slices as an SVG, without a script. When the user hovers over a slice,
  the browser shows its value and its share. On a narrow page, the legend goes under the pie.
- **Textual** draws the slices with half blocks (`▀`), two pixels in each cell, so that the pie
  is round in twice as many columns as rows. Its default height is 12 rows.

## Heatmaps

A `HeatmapView` shows a grid of values, each cell in the color of its value, with the legend of
the colors under it. For example, it shows the pickups by hour and weekday, or a result over two
parameters. Its `grid` is a `HeatmapGrid`: a row of values for each row label, and one value
for each column label.

| Qt | Textual | Web |
| --- | --- | --- |
| ![The heatmap shows pickup counts by day and hour](../images/guide/heatmap-qt.png) | ![A terminal grid shows the same pickup counts](../images/guide/heatmap-textual.png) | ![The browser heatmap shows pickup counts and a color legend](../images/guide/heatmap-web.png) |

```python
import composeui as cui

pickups: cui.HeatmapView = cui.child(
    cui.HeatmapView,
    title="Pickups",
    x=cui.Axis("Hour"),
    y=cui.Axis("Day"),
    legend_title="Pickups",
    show_values=True,
    grid=cui.HeatmapGrid(
        [[10, 20, 30], [50, None, 70]], columns=["0h", "6h", "12h"], rows=["Mon", "Tue"]
    ),
    color_scale=cui.ColorScale.sequential(),
)
```

- **Labels.** The labels of the columns and the rows are names or numbers. The first row of
  names is at the top, and the first row of numbers at the bottom. Give numbers finite and in
  increasing order. Each number is at the middle of its cell, and its cell goes halfway to the
  next number. So cells can have different widths. `values` can be a NumPy array of rows, and
  `columns` and `rows` NumPy arrays too. A value of `None` or NaN leaves its cell empty.
- **Colors.** `color_scale` gives each value its color (see
  [Color scales](tables.md#color-scales)). The scale goes from the lowest value to the highest,
  unless it has its own `low` and `high`. `legend_title` names the values over the legend.
- **Values in the cells.** With `show_values`, each cell writes its value, in black or white,
  whichever reads on its color. `value_format` gives the format of the values, such as
  `"{:.2f}"` or `"{:.0%}"`. The default is short: under a million, a whole value or a value of
  1000 or more is rounded to a whole number, and other values keep 3 significant digits.
  `value_color` writes all the values in one color, such as `"#ff0000"`. A value that is wider
  or taller than its cell is not written.
- **Axes.** `x` and `y` hold the titles and units of the axes. They are linear axes, without
  bounds: a log axis, a time axis, or bounds raise `ValueError`.
- **Hover and clicks.** Qt and the web show the labels and the value of the cell under the
  pointer. A click on a cell emits its column and its row from `clicked`, as indexes of the
  labels, for example to filter a table. Textual has no pointer.
- **What a study saves.** Nothing of a heatmap: its grid, its scale, its axes, and how it
  writes its values belong to the app.

Set a new `grid` to draw the heatmap again. A grid of the same cells keeps the user's zoom,
which `region` holds (see [The part shown](#the-part-shown)).

- **Qt** draws the cells over [pyqtgraph](https://www.pyqtgraph.org/) axes. A drag moves what the
  heatmap shows, or zooms, as its [toolbar](#the-toolbar) says. A double click shows all the
  cells again.
- **The web** draws the cells over [uPlot](https://github.com/leeoniya/uPlot) axes. A drag zooms,
  or moves what the heatmap shows, as its [toolbar](#the-toolbar) says. A double click zooms back
  out. The legend under the plot shows the cell under the pointer.
- **Textual** draws each cell as colored characters, as large as the room allows, without zoom.
- **The legend** of the colors is under the cells on each backend, as a `ColorLegendView` shows
  it.

## Report images

A chart on screen follows its window and its theme. The figure of a report has the size and
fonts of the page, and a light background. `composeui.core.chartimage` draws such a figure
from the data of the chart with Matplotlib (the `report` extra), for a `ChartView` or a
`HeatmapView`. The figure is the same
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
- A `PieChartView` saves the same way. Its figure shows all its slices, with their hatches, so
  that a page printed in black and white tells them apart. A pie has no zoom: the ranges do
  not change it.

Each backend offers this as Save Image. Its text is translated like the other built-in text.

- **Qt** offers it in the toolbar and in the context menu of the chart, at the region shown.
- **The web** offers it in the toolbar, with a format to pick, at the user's zoom.
- **Textual** offers it with the `s` key on a chart or a heatmap.

Without the `report` extra, the toolbar of Qt has no Save Image, and the context menu keeps the
Export of pyqtgraph. The web page draws a PNG of the chart itself. A pie chart then has no Save
Image on any backend, nor a toolbar on Qt, and a heatmap no image.
