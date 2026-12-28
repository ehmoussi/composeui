# Maps

A `MapView` shows geographic points over a street map that the user pans and zooms, for
example the places of pickups or of measurements. For a plot on numeric axes, use a
[`ChartView`](charts.md).

These sections cover the coordinates and the viewport, the points that carry data, the tiles, and
what each backend draws.

```python
import composeui as cui


@cui.define_view
class PickupsMainView(cui.MainView):
    app_title = "Pickup locations"
    extension = ".pickups"

    pickups: cui.MapView = cui.child(
        cui.MapView,
        title="Pickup locations",
        points=[
            cui.MapPoint(latitude=40.74, longitude=-73.99),
            cui.MapPoint(latitude=40.72, longitude=-73.97),
        ],
    )
```

## Coordinates, points, and viewport

- **Coordinates.** `MapPoint(latitude=..., longitude=...)` takes degrees, as keyword
  arguments. The longitude goes from -180 to 180. The latitude goes from -85.05112878 to
  85.05112878, the range of a Web Mercator map. A point out of range, or with a coordinate
  that is not finite, raises an error.
- **Points of a dataframe.** `points_of(frame, latitude, longitude)` from
  `composeui.core.dataframesource` gives the points of two columns of a pandas, Polars, or PyArrow
  frame. It leaves out the rows that miss a coordinate, or that are out of the map's range.
- **Points.** Set a new `points` list to draw the points again. The points are blue, unless a
  point has a value (see [Points that carry data](#points-that-carry-data)). The view does not
  limit the number of points: the app keeps a large dataset to a size that the map can show.
- **Automatic fit.** `center` and `zoom` are `None` by default. The map then fits the points, with
  32 pixels of padding on each side. It fits again when the points or the size of the map change.
  Points on both sides of the date line fit together. Without points, the map shows the world
  around latitude 0 and longitude 0, or around `world_longitude`. A single point shows at zoom 12.
- **A map of the world.** When the points spread over more than half of the world's longitudes, the
  automatic fit puts the widest gap between them at the sides of the map. This gap can be small.
  When a filter changes the points, the widest gap can be at another longitude, and the map then
  moves far. Set `world_longitude` to the longitude to keep in the middle, such as 160 for the
  Pacific. The fit then shows all the points around this longitude. When the points spread over
  half of the world or less, the map fits them alone, as without `world_longitude`. A map without
  points also takes this longitude. A number out of the range from -180 to 180 raises `ValueError`.
- **Your own center or zoom.** Set `center` to a `MapPoint` to fix the center, or set `zoom`
  to fix the zoom. Each one is independent: the other one still fits the points. The zoom
  goes from 0 to 19, the levels of OpenStreetMap. Qt can raise the minimum zoom to fill
  its widget, so a zoom limit or a very small map can stop the points from all fitting. The web
  keeps the zoom: a map taller than the world shows its background above and below.
- **The user's viewport.** After the user pans or zooms, `center` and `zoom` hold the
  user's viewport. New points, a new size, or another `world_longitude` then keep it. To fit the
  points again, set both `center` and `zoom` to `None`.
- **Height.** `height` is in pixels, 400 by default.
- **Pan and zoom.** The user drags to pan and turns the mouse wheel to zoom. On a map that
  has the focus, the arrow keys pan, and `+` and `-` zoom.
- **Signals.** `clicked` emits the latitude, then the longitude. `viewport_changed` emits
  no arguments, after a pan or a zoom of the user sets `center` and `zoom`. When code sets
  them, neither signal emits. The automatic fit emits no signal either, and leaves
  `center` and `zoom` at `None`.
- **State.** The [study](../user-guide/core-concepts.md#studies) saves `center` and `zoom`, and a
  saved `None` fits the points again. The study does not save `points`, `world_longitude`,
  `height`, `tiles`, `user_agent`, or the title. After a study opens, build the points again from
  the model: the automatic fit follows them.

## Points that carry data

A `MapMarker` is a `MapPoint` with a `value`, a `radius`, and a `text`. The map's `color_scale`
gives each value its color, and a legend under the map shows the scale. The text shows while the
pointer is over the point. For example, color earthquakes by their depth, size them by their
magnitude, and name their place, or color wind turbines by their availability.

```python
import composeui as cui


@cui.define_view
class TurbinesMainView(cui.MainView):
    app_title = "Wind farm"
    extension = ".farm"

    turbines: cui.MapView = cui.child(
        cui.MapView,
        title="Turbines",
        points=[
            cui.MapMarker(
                latitude=52.4006, longitude=-0.9471, value=0.97, radius=6, text="Turbine 1: 97%"
            ),
            cui.MapMarker(
                latitude=52.4026, longitude=-0.9495, value=0.91, radius=6, text="Turbine 2: 91%"
            ),
        ],
        color_scale=cui.ColorScale.sequential(low=0.9, high=1),
        legend_title="Availability",
        value_format="{:.0%}",
    )
```

- **Values.** `value` is a finite number, or `None`. NaN, a dataframe's missing value, gives
  `None`. Infinity raises `ValueError`.
- **Colors.** `color_scale` is a [`ColorScale`](color-scales.md), viridis by default. A
  scale without its own `low` or `high` takes the lowest or the highest value of the points.
  The points are translucent by default: their color is paler than in the legend.
  `point_opacity` changes it.
- **Radius.** `radius` is in pixels, 3 by default, as a `MapPoint`'s. It stays the same at
  every zoom. Compute it from your data, such as a magnitude. It is a positive, finite number:
  zero, a negative number or infinity raises `ValueError`.
- **Opacity.** `point_opacity` of the map goes from 0, invisible, to 1, opaque, and is 0.55 by
  default. It applies to every point, also to those without a value. Set it to 1 to give each point
  the color of the legend. An opaque point hides the points under it. With translucent points, the
  places where many points overlap are darker. A number out of range raises `ValueError`.
- **Text.** `text` shows in a box beside the pointer, while the pointer is over the point, as
  plain text: markup such as `<b>` shows as it is written. The points are drawn in the order of
  the list, so the last one is on top. Where points overlap, the box shows the text of the
  point on top. When that point has no text, the default `""`, no box shows.
  The text needs a pointer: the keyboard does not show it.
- **Points without a value.** When no point has a value, the points are blue, and the map
  shows no legend. When other points have a value, a point without one is gray.
- **Legend.** It shows the colors of the scale, with round values under them, in
  `value_format`, such as `"{:.0f}"`. By default, the values have the digits that tell them
  apart. `legend_title` names what the values tell, over the colors.
- **Points of a dataframe.** `points_of(frame, latitude, longitude, value="Depth",
  radius="Radius", text="Place")` gives a `MapMarker` for each row, with the value of the column
  `Depth`, the radius of the column `Radius`, and the text of the column `Place`. Each is
  optional. A row without a value keeps its point, gray when other rows have a value. A row
  without a radius takes the radius of 3 pixels, and a row without a text shows none. A radius
  that is not positive raises `ValueError`. A text that is not a string, such as a number, shows
  as `str` writes it.
- **State.** The study does not save `color_scale`, `legend_title`, `value_format`, or
  `point_opacity`, nor the points.

## Tiles and network access

The map draws the streets from the standard raster tiles of OpenStreetMap,
`https://tile.openstreetmap.org/{z}/{x}/{y}.png`. They need no API key, but they need
internet access. Set `tiles=False` to draw only the points, with no tile requests.

Follow the
[tile usage policy of OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/):

- **Keep the attribution.** The map shows **© OpenStreetMap contributors**.
- **Identify the app.** `user_agent` is optional. By default, it gives the name and the
  project address of ComposeUI. On Qt, set it to the name of your app and an address to
  contact you. On the web, the browser sends its own identity, and the page's origin as its
  referrer.
- **Keep the HTTP caching.** Neither backend downloads tiles in bulk or ahead of use.
- **Do not count on the public server.** It does not promise to be available, or to accept
  all traffic.

The tile server receives the IP address of the user and the area of the map that it
shows. The points are drawn on the user's machine, and are never sent to the tile server.
ComposeUI has no offline street map yet, and no other tile server.

## What each backend draws

- **Qt** shows the Qt Location QML plugin in a `QQuickWidget`. PySide6 includes the
  plugin: no other mapping package, browser engine, or QWebEngine is needed. One canvas
  draws all the points, not a QML item per point: it fills each point on its own, in the order
  of the list. When a point has a text, each move of the pointer looks for the point under it
  among all the points.
  A `QColorLegend` under the map shows the colors of the values. When you package the app as an
  executable, include `map.qml`, the Qt Location and Qt Positioning QML modules, and the
  location plugins.
- **The web** loads [deck.gl](https://deck.gl/), which ComposeUI serves itself, when the
  page first shows a map. A raster tile layer draws the streets, and a scatterplot layer
  draws the points on the GPU, and finds the point under the pointer there too. A map wider than
  the world shows the world again on each side, and its points too. The legend of
  the values is HTML under the map. The browser needs WebGL2. New points build the map again:
  it fits the points, or keeps the viewport of the user.
- **Textual** does not show a `MapView`. The other views of the app still show.

| Qt | Web |
| --- | --- |
| ![Three site markers appear on a tile-free Qt map](../images/widgets/MapView-qt.png) | ![The same three markers appear on a tile-free browser map](../images/widgets/MapView-web.png) |

The [Uber pickups example](../../src/examples/uberpickups.py) shows up to 10,000 pickups
for the hour that a slider picks
(`uv run --extra pyside6 python -m examples.uberpickups --backend qt`, or `web`). The
[world earthquakes example](../../src/examples/earthquakes/dashboard.py) shows the 5,000 strongest
of the events that its filters select, colored by their depth and sized by their magnitude. The
pointer over an event shows its magnitude, depth, and place.
