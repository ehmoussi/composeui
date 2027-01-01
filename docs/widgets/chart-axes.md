# Chart axes and reference lines

A [chart](charts.md) draws its series over an x axis and a y axis, and it can add a second y axis
and reference lines. In the short examples of this page, `chart` is a chart of your app.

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

The axes belong to the code of the app, as a title does. The
[study](../user-guide/core-concepts.md#studies) does not save them, and `tr` translates their
titles.

`Scale.LOG` makes an axis a log axis. A log axis leaves out what it cannot show: the chart
does not draw a point at an x of 0 or less, and a y of 0 or less leaves a gap. An x axis that
shows categories or bars stays linear. On a log y axis, the bars on the screen rise from
the power of 10 under the lowest one or from lower, so that it shows too: from 10 when the lowest
is 100. When `minimum` is the value of the lowest bar, that bar has no height.

An axis of numbers writes them in full, up to 15 significant digits, such as 0.25 or
100,000,000,000. The numbers stay in the axis' unit: 5,000 m² shows as 5,000, with "(m²)" in the
label. A number nearer to 0 than 0.001, or from 1e12, gets a power of 10, such as
`1e-8`. A log axis decides for each number apart. A linear axis writes all its numbers with a
power of 10, or none, so that they compare at a glance.

The ticks fall on round numbers. On a log axis, they are the digits of each power of 10, such as 1,
2, 3 to 9, then 10. A range with fewer than 3 of these, such as 1.2 to 1.25, gets even steps. On a
linear axis, they are steps of 1, 2, or 5 times a power of 10.

The backends differ in these points:

- **The web** writes the numbers in the browser's language, such as 0,25 in French. A linear axis
  can also step by 2.5. When a log axis has too many digits to label, the web leaves some labels
  out. On a phone, long numbers get powers of 10, to leave the plot its room. Where the numbers
  along the bottom would touch, the web labels one tick in 2 or more.
- **Qt and Textual** write the numbers in English, such as 1,000.25. When a log axis has too many
  digits, they keep 1, 2 and 5, then the powers of 10 alone, then one power in several.
- **Qt** keeps pyqtgraph's ticks on a linear axis. On a linear axis with a title but no unit,
  pyqtgraph puts a factor for large or small numbers in the title, such as "(x1e+09)". A linear
  axis decides between numbers in full and powers of 10 by the end of the range that it shows.
  Where the numbers along the bottom would touch, it writes one in 2 or more.
- **Textual** gives an axis as many ticks as its size leaves room for. Horizontal bars at numbers,
  and horizontal histograms, write the numbers where they stand with up to 6 significant digits.

On every backend, an axis of times or of categories keeps its own ticks.

Where the names of the categories along the bottom would touch, Qt, the web, and a saved image write
one name in 2 or more, such as 00:00, 02:00, 04:00. Textual leaves out the names that have no room.
All the bars stay. On Qt and the web, the names left out come back when there is room for them,
after a zoom or in a wider window, and the mouse over a bar shows its category. When the names are
long, [horizontal bars](charts.md#horizontal-bars) show them all.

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
  shows them over the user's zoom (see [The part shown](chart-interactions.md#the-part-shown)).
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
[report images](charts.md#report-images) with matplotlib's dates. Textual places its ticks at round
times, as many as fit the chart's width.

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![Units sold use the left axis and revenue uses the logarithmic right axis](../images/guide/dual-axis-web.png) | ![Units sold use the left axis and revenue uses the logarithmic right axis, on Qt](../images/guide/dual-axis-qt.png) | ![Units sold use the left axis and revenue uses the logarithmic right axis, in a terminal](../images/guide/dual-axis-textual.png) |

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

| Web | Qt | Textual |
| --- | --- | --- |
| ![The heat sink study's chart marks the temperature limit with a dashed line across the curves](../images/heatsink_study-web.png) | ![The heat sink study's chart marks the temperature limit with a dashed line across the curves, on Qt](../images/heatsink_study-qt.png) | ![The heat sink study's chart marks the temperature limit with a line across the curves, in a terminal](../images/heatsink_study-textual.png) |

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
