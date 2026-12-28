# Color scales

A `ColorScale` gives a value its color between a low and a high value, such as a temperature from
blue to red. A table colors the cells of a column by it, a map its points and its areas (see
[Points that carry data](maps.md#points-that-carry-data) and
[Areas colored by value](maps.md#areas-colored-by-value)), and a `ColorLegendView` shows which value
each color stands for.

```python
import composeui as cui

scale = cui.ColorScale.sequential(low=0, high=100)
scale.color(25)  # "#3b528b"
scale.color(150)  # "#fde725": past `high`, the color of `high`
scale.color(None)  # None: no color
```

- **`ColorScale.sequential()`** is viridis: dark blue for low values, to yellow for high
  values. It stays readable in grayscale and with color blindness.
- **`ColorScale.rainbow()`** is Turbo: dark blue for low values, through cyan, green and
  yellow, to dark red. It is the rainbow that simulation tools often show, without the false
  bands of light of the older "jet". Unlike viridis, it isn't readable in grayscale or with
  color blindness.
- **`ColorScale.diverging(middle=0)`** is ParaView's "Cool to Warm": blue below `middle`,
  gray on it, and red above it. The blue half covers `low` to `middle`, and the red half
  `middle` to `high`, so `middle` stays gray in any range.
- **`ColorScale(colors, low=..., high=..., middle=...)`** is a scale of your own: two
  `#rrggbb` colors at least, evenly spaced from `low` to `high`. A value between two colors
  takes a color between theirs.

A value below `low` takes the color of `low`, and a value above `high` the color of `high`.
`None`, NaN, and text take no color. The colors are data: they are the same in every theme.

A scale without `low` or `high` needs a range from elsewhere. A table gives it the range of
the column's numbers (see [Colored columns](#colored-columns)). Elsewhere, give it to
`color(value, low=..., high=...)`. `colors_of(values, low=..., high=...)` colors a
list or a NumPy array at once. `table(count)` gives `count` colors evenly spaced from the first
to the last, for example for a lookup table. `positions_of(values, low=..., high=...)` gives
where each number of a NumPy array falls on the scale, from 0 to 1, NaN for no value: the place of
its color in such a table. A [mesh's field](meshes.md#fields) uses them.

Values that are equal but for the rounding of their computation take one color. A range is that
narrow when its width is at most 1e-12 times its largest end, in absolute value. The values then
take the color of the middle of the scale, as equal values do. With `middle`, they take the gray
on it, or the last color on their side of it. A column, a heatmap and a mesh's field follow this
rule too, also in a range that the app gives. Integers are exact, and keep their colors. The rule
doesn't apply to rounding around 0, such as from -1e-17 to 1e-17: only the app can
tell that these values are 0. Give the scale its own `low` and `high` there.

A `TableView` colors its cells through `cell_styles` (see
[How cells and headers look](tables.md#how-cells-and-headers-look)). The text on each cell is black
or white, whichever reads better. Here, `scale` is the scale of the example above:

```python
import composeui as cui

temperatures = [12.5, 48.0, 96.1]
table.rows = [[f"{value:.1f}"] for value in temperatures]
table.cell_styles = {
    (row, 0): cui.CellStyle(background=scale.color(value))
    for row, value in enumerate(temperatures)
}
```

## Colored columns

A `RecordTableView` colors a column by the `color_scale` of its `Column`. A
[`SourceTableView`](large-tables.md) colors the columns of `column_colors`, a `ColorScale` by column
name:

```python
import attrs

import composeui as cui


@attrs.frozen
class Sample:
    name: str
    temperature: float


SAMPLES = [Sample("a", 12.5), Sample("b", 48.0), Sample("c", 96.1)]


@cui.define_view
class SamplesView(cui.VerticalView):
    small: cui.RecordTableView[Sample] = cui.child(
        cui.RecordTableView[Sample],
        columns=[
            cui.Column("name", "Name"),
            cui.Column("temperature", "Temperature", color_scale=cui.ColorScale.sequential()),
        ],
        records=SAMPLES,
    )
    large: cui.SourceTableView = cui.child(
        cui.SourceTableView,
        source=cui.ListSource(Sample, {"name": "Name", "temperature": "Temperature"}, SAMPLES),
        column_colors={"temperature": cui.ColorScale.sequential()},
    )
```

![Temperature cells follow a color scale in both tables](../images/guide/table-colors-web.png)

- **A scale without a range takes the column's.** The range goes from the lowest to the
  highest number of the column, in all the rows, also the rows that the search and the
  filters hide. So a cell keeps its color while the user filters. NaN and the infinities
  are left out.
- **The range follows the rows.** New records, or the source's `changed`, compute it again.
- **A large table asks its source for the range** (`column_range`): with the order of its
  rows when the source changed, alone when `column_colors` changed. On Qt and Textual, a job
  reads it from a source of 100,000 rows or more. A scale with a `low` and a `high` asks for
  nothing.
  `ListSource`, `DataFrameSource`, and `SqliteSource` compute the range: the frame's library
  or SQLite does the work, not Python. SQLite reads each end from the column's index, or else
  reads the whole column: index a column that a large table colors. A source of your own
  without `column_range` needs scales with a `low` and a `high`, else the table raises a
  `TypeError`.
- **A cell's own background wins.** On a `RecordTableView`, a `CellStyle` of `cell_styles`
  with a `background` keeps it. A `CellStyle` without one, for example with a mark only, takes
  the column's color.
- **The text is black or white,** whichever reads better on the color.

The study does not save the scales: the app sets them.

Qt and the web color the cell. Textual colors the text of a small table's cell, as for
`cell_styles`, and the whole cell in a [large table](large-tables.md). Qt and Textual show a
selected row of a large table in the selection's colors.

## A color legend

A `ColorLegendView` shows the colors of its `scale` in a bar, with round values under the
bar. Its `title` goes over the bar:

```python
import composeui as cui


@cui.define_view
class ResultsView(cui.VerticalView):
    legend: cui.ColorLegendView = cui.child(
        cui.ColorLegendView, scale=cui.ColorScale.diverging(), title="Stress (MPa)"
    )
```

| Qt | Textual | Web |
| --- | --- | --- |
| ![The legend labels the stress scale in MPa](../images/guide/color-legend-qt.png) | ![The terminal labels the same stress scale](../images/guide/color-legend-textual.png) | ![The browser shows the same stress scale in MPa](../images/guide/color-legend-web.png) |

The bar runs from the color of `low` to the color of `high`: the scale's own, else the
legend's `low` and `high` fields. Without a range, the legend shows no values. Set `low`
and `high` when the values are known, for example `legend.low, legend.high = -2.0, 5.0`. When
all the values are equal, the legend shows one value, with 6 significant digits, or rounded to a
whole number from a million.

`value_format` sets how the legend writes its values, such as `"{:.3g}"` for 3 significant digits
or `"{:.1f} MPa"` for one decimal and a unit. By default, the legend writes the digits that tell
the values apart. A format with too few digits can write the same text under two ticks.

A colored table fills the legend of a column with its scale and the range it uses, and
fills it again when the range changes:

```python
# in a view with a `table` and a `legend`
self.table.fill_legend("temperature", self.legend)  # a column's field, or its name
```

The study does not save `scale`, `low`, `high`, or `value_format`: the app sets them.

What each backend shows:

- **Qt** paints the bar with a gradient, and the values under ticks.
- **Textual** colors a row of cells, and writes the values under them. A value that would
  touch or overlap the one before it is left out.
- **The web** shows the bar as a CSS gradient, and the values under it.
