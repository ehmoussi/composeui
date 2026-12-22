# Chart zoom, toolbar, and clicks

The user zooms into a [chart](charts.md), hides its series, clicks it, and selects an x range. The
app reads what the user does, and sets the part shown. In the short examples of this page, `chart`
is a chart of your app.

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
  raises `ValueError`. A range can be dates on a [time axis](chart-axes.md#dates-and-times). With
  categories, it is positions: 0 is the middle of the first category. A range left `None` fits the
  data. A log axis cannot show a range that starts at 0 or less, and fits its data.
- **The [second y axis](chart-axes.md#a-second-y-axis).** It has no range of its own: `y2` follows
  `y` in proportion.
- **The user's changes only.** `region_changed` is emitted once for each zoom or move, when it
  ends, and once when the user goes back to all the data. It is not emitted when the app sets
  `region`.
- **The last one wins.** A region that the app sets takes the place of the user's, also when it
  is the region that the app set before.
- **What clears it.** New points, colors or titles keep the region. New
  [bounds](chart-axes.md#axis-bounds) or another scale of an axis clear the range of that axis. A
  change of [`horizontal`](charts.md#horizontal-bars) clears both ranges.
- **Not saved in a [study](../user-guide/core-concepts.md#studies).** The region is where the user
  is, not data: it comes back with the session, after the page reloads or the code changes.

A [`HeatmapView`](pie-charts-and-heatmaps.md#heatmaps) has the same `region`, with the two ranges in
the values of its labels when they are numbers. A `grid` with other cells clears it. Qt and the web
show the region, and Textual shows it on a `ChartView` only.

## The toolbar

On Qt and the web, a `ChartView` and a `HeatmapView` have a row of buttons over them. Each one is
an icon, named by its tooltip:

- **Zoom.** A drag zooms into what the mouse crosses. Flat along an axis, it zooms that axis.
  Diagonal, it zooms into a rectangle.
- **Pan.** A drag moves what the chart shows.
- **Reset View.** It shows all the data again, as a double click does. It is enabled only when the
  chart shows a part of the data.
- **Save Image.** It saves the chart as a [report image](charts.md#report-images).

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

A [`PieChartView`](pie-charts-and-heatmaps.md#pie-charts) has Save Image alone in its toolbar.
Textual has no toolbar: the `s` key saves the image.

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
  [Report images](charts.md#report-images)).

## Clicks on a chart

A click on the chart emits its point from `clicked`, in the values of the axes (`x`, then
`y`). Clicks work in Qt and on the web. On the web, a drag zooms instead: when the pointer
moves more than 3 pixels during a click, the click is a drag. A terminal has no pointer to
click with.

In [`src/examples/earthquakes/analysis_app.py`](../../src/examples/earthquakes/analysis_app.py), a
click on the chart of the Gutenberg-Richter law picks the magnitude of completeness, and the
analysis runs again from it.

## Select an x range

On Qt and the web, hold Shift and drag with the left mouse button across a `ChartView`.
A band shows the selected range. Release the button to emit `range_selected` once.
The chart keeps its zoom. Textual does not support this gesture.

The signal gives two floats in the units of the x axis, lower value first, even on a log axis.
For example, use the two times to filter a table of measurements. The limits can fall between
points. For categories, the values are positions along the category axis. With horizontal bars,
drag vertically along that axis. A drag of 3 pixels or less along the x axis emits no range,
and a Shift-click does not emit `clicked`.
