# Pie charts and heatmaps

A pie chart and a heatmap have views of their own, not a [`ChartView`](charts.md): a `PieChartView`
shows the parts of a total, and a `HeatmapView` the values of a grid.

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
  [The toolbar](chart-interactions.md#the-toolbar)).
- **Colors.** Each backend colors the slices in the order of the series' colors, as a
  [chart's](charts.md#colors-fill-steps-and-height),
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
  `columns` and `rows` NumPy arrays too. A value of `None` or NaN leaves its cell empty. Where the
  names of the columns would touch, Qt, the web, and a saved image write one name in 2 or more.
  Textual leaves out the names that have no room.
- **Colors.** `color_scale` gives each value its color (see
  [Color scales](color-scales.md)). The scale goes from the lowest value to the highest,
  unless it has its own `low` and `high`. `legend_title` names the values over the legend. For
  values that cover several powers of ten, or for plain bands of color, see
  [Logarithm, bands and inverted colors](color-scales.md#logarithm-bands-and-inverted-colors).
- **Values in the cells.** With `show_values`, each cell writes its value, in black or white,
  whichever reads on its color. `value_format` gives the format of the values, such as
  `"{:.2f}"` or `"{:.0%}"`. The default is short: under a million, a whole value or a value of
  1000 or more is rounded to a whole number, and other values keep 3 significant digits.
  `value_color` writes all the values in one color, such as `"#ff0000"`. A value that is wider
  or taller than its cell is not written.
- **[Axes](chart-axes.md#axes).** `x` and `y` hold the titles and units of the axes. They are linear
  axes, without bounds: a log axis, a time axis, or bounds raise `ValueError`.
- **Hover and clicks.** Qt and the web show the labels and the value of the cell under the
  pointer. A click on a cell emits its column and its row from `clicked`, as indexes of the
  labels, for example to filter a table. Textual does neither.
- **What a study saves.** Nothing of a heatmap: its grid, its scale, its axes, and how it
  writes its values belong to the app.

Set a new `grid` to draw the heatmap again. A grid of the same cells keeps the user's zoom,
which `region` holds (see [The part shown](chart-interactions.md#the-part-shown)).

- **Qt** draws the cells over [pyqtgraph](https://www.pyqtgraph.org/) axes. A drag moves what the
  heatmap shows, or zooms, as its [toolbar](chart-interactions.md#the-toolbar) says. A double click
  shows all the cells again.
- **The web** draws the cells over [uPlot](https://github.com/leeoniya/uPlot) axes. A drag zooms, or
  moves what the heatmap shows, as its [toolbar](chart-interactions.md#the-toolbar) says. A double
  click zooms back out. The legend under the plot shows the cell under the pointer.
- **Textual** draws each cell as colored characters, as large as the room allows, without zoom.
  Each cell is at least one character. When the grid needs more room than it has, the cells scroll
  with the arrow keys, Page Up, Page Down or the mouse wheel. The labels follow their rows and
  columns, and the titles stay in place. A value or a label that an edge cuts is not written.
- **The legend** of the colors is under the cells on each backend, as a `ColorLegendView` shows
  it.
