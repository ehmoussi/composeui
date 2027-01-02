# Maps

A `MapView` shows geographic points and areas over a street map that the user pans and zooms, for
example the places of pickups or of measurements, or towns colored by their population. For a plot
on numeric axes, use a [`ChartView`](charts.md).

These sections cover the coordinates and the viewport, the points that carry data, the points that
the user selects, the areas, the points counted in hexagons, the tiles, and what each backend
draws.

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
- **Automatic fit.** `center` and `zoom` are `None` by default. The map then fits the points and the
  areas, with 32 pixels of padding on each side. It fits again when the points, the areas or the
  size of the map change. Points and areas on both sides of the date line fit together. Without
  points and areas, the map shows the world around latitude 0 and longitude 0, or around
  `world_longitude`. A single point shows at zoom 12.
- **A map of the world.** When the points spread over more than half of the world's longitudes, the
  automatic fit puts the widest gap between them at the sides of the map. This gap can be small.
  When a filter changes the points, the widest gap can be at another longitude, and the map then
  moves far. Set `world_longitude` to the longitude to keep in the middle, such as 160 for the
  Pacific. The fit then shows all the points around this longitude. When the points spread over half
  of the world or less, the map fits them alone, as without `world_longitude`. A map without points
  and areas also takes this longitude. The areas count as the points do. A number out of the range
  from -180 to 180 raises `ValueError`.
- **Your own center or zoom.** Set `center` to a `MapPoint` to fix the center, or set `zoom` to fix
  the zoom. Each one is independent: the other one still fits the points and the areas. The zoom
  goes from 0 to 19, the levels of OpenStreetMap. Qt can raise the minimum zoom to fill its widget,
  so a zoom limit or a very small map can stop the points from all fitting. The web keeps the zoom:
  a map taller than the world shows its background above and below.
- **The user's viewport.** After the user pans or zooms, `center` and `zoom` hold the user's
  viewport. New points or areas, a new size, or another `world_longitude` then keep it. When code
  gives `center` or `zoom` another value, the map moves there, also when the user moved it just
  before. To fit the points and the areas again, set both `center` and `zoom` to `None`.
- **Height.** `height` is in pixels, 400 by default.
- **Pan and zoom.** The user drags to pan and turns the mouse wheel to zoom. On a map that
  has the focus, the arrow keys pan, and `+` and `-` zoom.
- **Signals.** `clicked` emits the latitude, then the longitude. For the point or the area clicked,
  see [Select points](#select-points) and [Areas colored by value](#areas-colored-by-value).
  `viewport_changed` emits no arguments, after a pan or a zoom of the user sets `center` and `zoom`.
  When code sets them, neither signal emits. The automatic fit emits no signal either, and leaves
  `center` and `zoom` at `None`.
- **State.** The [study](../user-guide/core-concepts.md#studies) saves `center` and `zoom`, and a
  saved `None` fits the points and the areas again. It also saves `selected_keys` (see
  [Select points](#select-points)). The study does not save `points`, `areas`, `selection_mode`,
  `world_longitude`, `height`, `background`, `user_agent`, or the title. After a study opens, build
  the points and the areas again from the model: the automatic fit follows them.

## Points that carry data

A `MapMarker` is a `MapPoint` with a `value`, a `radius`, and a `text`. It can also have a `key`,
which lets the user [select it](#select-points). The map's `color_scale` gives each value its
color, and a legend under the map shows the scale. The text shows while the pointer is over the
point. For example, color earthquakes by their depth, size them by their magnitude, and name their
place, or color wind turbines by their availability.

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
                latitude=52.4006, longitude=-0.9471, value=0.99, radius=9, text="Turbine 1: 99%"
            ),
            cui.MapMarker(
                latitude=52.4026, longitude=-0.9495, value=0.91, radius=9, text="Turbine 2: 91%"
            ),
            cui.MapMarker(
                latitude=52.4040, longitude=-0.9441, value=0.95, radius=9, text="Turbine 3: 95%"
            ),
        ],
        point_opacity=1,
        color_scale=cui.ColorScale.sequential(low=0.9, high=1),
        legend_title="Availability",
        value_format="{:.0%}",
    )
```

| Web | Qt |
| --- | --- |
| ![Three turbines on a street map take their color from the legend of the availability](../images/guide/map-values-web.png) | ![Three turbines on a street map take their color from the legend of the availability, on Qt](../images/guide/map-values-qt.png) |

- **Values.** `value` is a finite number, or `None`. NaN, a dataframe's missing value, gives
  `None`. Infinity raises `ValueError`.
- **Colors.** `color_scale` is a [`ColorScale`](color-scales.md), viridis by default. A
  scale without its own `low` or `high` takes the lowest or the highest value of the points.
  With a [`LogSpacing`](color-scales.md#logarithm-bands-and-inverted-colors), it starts from the
  lowest value over 0. When no value is over 0, the points are blue, and the map shows no legend.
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
- **Legend.** It shows the colors of the scale, with values under them, in
  `value_format`, such as `"{:.0f}"`. By default, the values have the digits that tell them
  apart. `legend_title` names what the values tell, over the colors.
- **Points of a dataframe.** `points_of(frame, latitude, longitude, value="Depth", radius="Radius",
  text="Place")` gives a `MapMarker` for each row, with the value of the column `Depth`, the radius
  of the column `Radius`, and the text of the column `Place`. Each is optional. A row without a
  value keeps its point, gray when other rows have a value. A row without a radius takes the radius
  of 3 pixels, and a row without a text shows none. A radius that is not positive raises
  `ValueError`. A text that is not a string, such as a number, shows as `str` writes it.
  `key="Code"` gives each point the key of the column `Code`: the user cannot select the point of a
  row without one.
- **State.** The study does not save `color_scale`, `legend_title`, `value_format`, or
  `point_opacity`, nor the points.

## Select points

The user clicks a point to select it. The app names each point with a `key`, such as the code of a
station, so that a map and a table can share one selection:

```python
import attrs
import composeui as cui


@attrs.frozen
class Station:
    code: str
    name: str
    latitude: float
    longitude: float


STATIONS = [
    Station("A12", "Louvre", 48.861, 2.336),
    Station("B07", "Bastille", 48.853, 2.369),
    Station("C33", "Nation", 48.848, 2.396),
]


@cui.define_view
class StationsMainView(cui.MainView):
    app_title = "Stations"
    extension = ".stations"

    places: cui.MapView = cui.child(
        cui.MapView,
        title="Stations",
        selection_mode=cui.SelectionMode.MULTIPLE,
        points=[
            cui.MapMarker(
                latitude=station.latitude,
                longitude=station.longitude,
                radius=8,
                text=station.name,
                key=station.code,
            )
            for station in STATIONS
        ],
        point_opacity=1,
    )
    table: cui.SourceTableView = cui.child(
        cui.SourceTableView, selection_mode=cui.SelectionMode.MULTIPLE
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.table.source = cui.ListSource(
            Station, {"code": "Code", "name": "Station"}, STATIONS, id_field="code"
        )
        self.places.selection_changed.connect(self.select_in_table)
        self.table.selection_changed.connect(self.select_on_map)

    def select_in_table(self) -> None:
        self.table.selected_ids = self.places.selected_keys

    def select_on_map(self) -> None:
        self.places.selected_keys = self.table.selected_ids
```

| Web | Qt |
| --- | --- |
| ![Bastille has a dark ring on the map, and its row is selected in the table](../images/guide/map-selection-web.png) | ![Bastille has a dark ring on the map, and its row is selected in the table, on Qt](../images/guide/map-selection-qt.png) |

- **Keys.** `key` is a text or an integer. Another type, such as a float, raises `TypeError`. The
  points that have the same key are selected together. The user cannot select a point without a
  key. `points_of(..., key="code")` reads the keys from a column. Use a key, not the index of the
  point: `points_of` leaves out the rows without coordinates, so a point and its row can have
  different indexes.
- **Selection mode.** `selection_mode` is `None` by default, and a click selects nothing. With
  `SelectionMode.SINGLE`, a click replaces the point selected. With `SelectionMode.MULTIPLE`, a
  click adds the point, and a second click removes it. A click beside the points and the areas keeps
  the selection.
- **Selected keys.** `selected_keys` holds the keys in the order of the clicks. `selection_changed`
  emits them when the user changes them, not when code sets them. The app can set `selected_keys`
  in each mode. The map ignores a key twice in the list. With `SINGLE`, more than one key raises
  `ValueError`. When code sets `selection_mode` to `SINGLE`, the map keeps the first key only. A
  study with several keys opens with the first one on such a map.
- **New points.** The keys stay when the map gets new `points`. When a point leaves the map, its
  key stays in `selected_keys`, and the map marks the point again once it is back.
- **A linked table.** When a `SourceTableView` gets a new order or new records, it deselects the
  rows that its search or its filters hide. To keep the points that the user selects on the map,
  clear `search` and `filters` before you set `selected_ids`.
- **Drawing.** The map draws the selected points over the others, in a dark ring and a white one.
  They are opaque, whatever `point_opacity`.
- **A click on a point.** `point_clicked` emits the `MapPoint` or `MapMarker` clicked, in each mode
  and also without a key. It follows `clicked` and `selection_changed`. When several points are
  under the pointer, the map takes the one on top: a selected one, else the last of the list. A
  click less than 5 pixels from the edge of a point also counts. On the web, when the app has moved
  or removed the point before the server gets the click, the click selects nothing, not even an area
  under the point.
- **Keyboard.** The keyboard does not select points. Link the map to a table, as in the example,
  for the users who need it.
- **State.** The study saves `selected_keys`, but not `selection_mode`.

## Areas colored by value

An area is a region of the map, such as a town, a district or a plot of land. `areas_of` reads the
areas of a GeoJSON file, a common format for the outlines of regions. `areas` draws them under the
points:

```python
import json
import tempfile
from pathlib import Path

import composeui as cui

# two districts, as a GeoJSON file gives them
DISTRICTS = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"code": "N", "name": "North"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[2.3, 48.86], [2.4, 48.86], [2.35, 48.9], [2.3, 48.86]]],
            },
        },
        {
            "type": "Feature",
            "properties": {"code": "S", "name": "South"},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[2.3, 48.86], [2.4, 48.86], [2.35, 48.82], [2.3, 48.86]]],
            },
        },
    ],
}
file = Path(tempfile.mkdtemp()) / "districts.geojson"
file.write_text(json.dumps(DISTRICTS), encoding="utf-8")


@cui.define_view
class DistrictsMainView(cui.MainView):
    app_title = "Bikes by district"
    extension = ".districts"

    districts: cui.MapView = cui.child(
        cui.MapView,
        title="Bikes by district",
        areas=cui.areas_of(file, key="code", text="name", values={"N": 120, "S": 45}),
        area_legend_title="Bikes",
        selection_mode=cui.SelectionMode.SINGLE,
    )
    chosen: cui.LabelView = cui.child(cui.LabelView, text="Click a district")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.districts.area_clicked.connect(self.show_district)

    def show_district(self, area: cui.MapArea) -> None:
        self.chosen.text = f"{area.text}: {area.value:.0f} bikes"
```

The [Vélib' example](../../src/examples/velib.py) colors the 20 districts of Paris in this way.
Here, the user selected one:

| Web | Qt |
| --- | --- |
| ![The districts of Paris are colored from light to dark red, and one has a thick dark outline](../images/guide/map-areas-web.png) | ![The districts of Paris are colored from light to dark red, and one has a thick dark outline, on Qt](../images/guide/map-areas-qt.png) |

- **The file.** `areas_of` takes the path of a file, or its content already read, as a `dict`. Each
  feature with a polygon gives an area, with its islands and its holes. `areas_of` leaves out the
  other features, such as points and lines. The coordinates are in degrees (WGS 84), as GeoJSON
  asks. A file with coordinates in meters, or a damaged file, raises `ValueError`.
- **Keys and texts.** `key` and `text` are the names of properties of the features, such as the code
  and the name of a town. Without `key`, the `id` of the feature names the area. A key is a text or
  a whole number, as a point's. The text shows while the pointer is over the area, as plain text. A
  property that no area has raises `ValueError`.
- **Values.** `values` gives the value of each area by its key, such as
  `dict(zip(frame["code"], frame["bikes"]))` for two columns of a dataframe. When no area has a key
  of `values`, `areas_of` raises `ValueError`: often, the keys are texts in the file and numbers in
  `values`.
- **New values.** Reading a detailed file takes time. Read it once, and give the areas their new
  values with `attrs.evolve`, which keeps the outlines:
  `view.areas = [attrs.evolve(area, value=bikes.get(area.key)) for area in view.areas]`. Here,
  `view` is the `MapView`, and `bikes` a `dict` of the values by key. On the web, the page then
  gets the new colors and texts without the outlines, which it already has. It gets all the outlines
  again when the app adds, removes or reorders areas, or makes them again from their coordinates.
- **Colors.** `area_color_scale` is a [`ColorScale`](color-scales.md), viridis by default. It is not
  the `color_scale` of the points. A scale without its own `low` or `high` takes the lowest or the
  highest value of the areas. The areas also have a legend of their own, above the points' one, with
  `area_legend_title` and `area_value_format`. When no area has a value, the areas are blue, and
  this legend does not show. When other areas have a value, an area without one is gray. As for the
  points, a [`LogSpacing`](color-scales.md#logarithm-bands-and-inverted-colors) starts from the
  lowest value over 0.
- **Opacity.** `area_opacity` goes from 0 to 1, and is 0.55 by default: the streets show through the
  areas, whose colors are then paler than in the legend. A number out of range raises `ValueError`.
- **Click and selection.** `area_clicked` emits the `MapArea` that the user clicks, after `clicked`
  and `selection_changed`. With a `selection_mode`, the click also selects the area by its key, as
  it does [a point](#select-points). The user cannot select an area without a key. A selected area
  has a thick dark outline with white edges. `selected_keys` holds the keys of the points and of the
  areas together: a point and an area of the same key are selected together. A point takes the click
  before the area under it. A click in a hole is not on the area. Where areas overlap, the last of
  the list is on top.
- **Your own areas.** `MapArea(polygons=..., value=..., text=..., key=...)` makes an area from
  outlines that the app has. `polygons` holds the coordinates of a GeoJSON `MultiPolygon`: a list of
  polygons. Each polygon is a list of rings: its outline, then its holes. Each ring is a list of
  points, each a longitude and then a latitude.
- **The date line.** The map cuts an area across the date line there, and draws both pieces. The
  outline shows the cut. The map takes a side longer than 180 degrees of longitude as a side that
  crosses the date line. For an area wider than 180 degrees, give points along its sides, less than
  180 degrees apart.
- **Detailed outlines.** The map keeps every point of the outlines. On the web, the page gets them
  all when it opens, and again when the outlines change. Before you use a file of several megabytes,
  simplify its outlines with a tool such as [mapshaper](https://mapshaper.org/).
- **State.** The study does not save the areas, nor how they are drawn. It saves `selected_keys`.

## Points counted in hexagons

On a map of tens of thousands of points, the points hide each other. Count them in the hexagons of a
grid instead. A `HexagonGrid` finds the hexagon of each point, and gives the areas that
the map draws, colored by their counts:

```python
import composeui as cui

GRID = cui.HexagonGrid(width=500, latitude=40.7)  # 500 m, in New York


@cui.define_view
class DensityMainView(cui.MainView):
    app_title = "Pickups by hexagon"
    extension = ".density"

    pickups: cui.MapView = cui.child(
        cui.MapView, title="Pickups by hexagon", area_legend_title="Pickups"
    )

    def show(self, latitudes: list[float], longitudes: list[float]) -> None:
        self.pickups.areas = GRID.areas(GRID.count(latitudes, longitudes), text="Pickups: {:,}")


view = DensityMainView()
view.show([40.7411, 40.7412, 40.7211], [-73.9897, -73.9896, -73.9701])
print([area.text for area in view.pickups.areas])  # ['Pickups: 2', 'Pickups: 1']
```

The [Uber pickups example](../../src/examples/uberpickups.py) shows the 73,373 pickups of an hour in
this way, in about 2,250 hexagons. These screenshots use made-up rows:

| Web | Qt |
| --- | --- |
| ![Hexagons cover Manhattan and parts of Brooklyn, purple at the edges and yellow in the middle](../images/guide/map-hexagons-web.png) | ![Hexagons cover Manhattan and parts of Brooklyn, purple at the edges and yellow in the middle, on Qt](../images/guide/map-hexagons-qt.png) |

- **Width.** `width` is the distance between two opposite sides of a hexagon, in meters. The
  hexagons keep this size on the ground when the user zooms. A map stretches the world away from the
  equator, so the width is exact at `latitude` only. Give the latitude of the place that the map
  shows. All the hexagons have the same size on the map.
- **Counts.** `count(latitudes, longitudes)` gives the count of each hexagon that holds a point, by
  its number (its cell). It takes two columns of a dataframe, or two lists. It keeps each point: the
  sum of the counts is the number of points. Python counts about 500,000 points a second. For more
  than about 50,000 points, count in a [job](../user-guide/threads.md).
- **Other values.** `areas` takes the value of each cell, not only its count. For a mean, group your
  data by `cells(latitudes, longitudes)`, which gives the cell of each point. A cell whose value is
  `None` or NaN has no color of the scale, and no text.
- **Counts kept in a database.** The same `width` and `latitude` always give the same cells. When
  the data does not change, count it once and keep the counts by cell. The example counts a million
  pickups by hour as it imports them. A move of its slider then reads only the counts of the hour.
- **Colors.** Often, a few hexagons hold most of the points. With
  `area_color_scale=cui.ColorScale.sequential(spacing=cui.LogSpacing())`, the others keep different
  colors.
- **Refused points.** NaN, a longitude beyond 180 degrees, or a latitude beyond about 85 degrees,
  where the map ends, raises `ValueError`.
- **Clicks and selection.** The hexagons are areas, with their cell as `key`:
  [the user selects them](#areas-colored-by-value) as any other area.

## Tiles and network access

The map draws the streets from the standard raster tiles of OpenStreetMap,
`https://tile.openstreetmap.org/{z}/{x}/{y}.png`. They need no API key, but they need
internet access. Set `background=None` to draw only the points and the areas, with no tile
requests.

### Another tile server

For a company's own server, a network without internet access, or another style of map, set
`background` to a `TileServer`:

```python
import composeui as cui


@cui.define_view
class PumpsMainView(cui.MainView):
    app_title = "Pumps"
    extension = ".pumps"

    pumps: cui.MapView = cui.child(
        cui.MapView,
        points=[cui.MapPoint(latitude=48.86, longitude=2.35)],
        background=cui.TileServer(
            "https://tiles.example.org/{z}/{x}/{y}.png", attribution="© Example"
        ),
    )


if __name__ == "__main__":
    needs = cui.PageNeeds(data_from=["https://tiles.example.org"])
    cui.run(PumpsMainView, web_settings=cui.WebSettings(page_needs=needs))
```

- **The address.** It holds `{z}`, `{x}` and `{y}` once each: the zoom, the column and the row of a
  tile. The site before the path holds none of them. Another address, such as one with `{s}`, raises
  `ValueError`. The server gives images of 256 x 256 pixels, cut as the tiles of OpenStreetMap are,
  for the zooms from 0 to 19. Vector tiles do not show.
- **The attribution.** The map shows it as plain text. On the web, `attribution_url` makes it a
  link.
- **The page's agreement.** On the web, the browser asks the server itself. The page refuses other
  sites, so the app agrees to the server in
  [`WebSettings.page_needs`](../user-guide/javascript-widgets.md#ask-for-what-the-page-refuses).
  Without this, the map shows the countries in place of the tiles, and the log gives the line to
  write.
- **What the server allows.** On the web, the server must let other sites read its tiles, with the
  header `Access-Control-Allow-Origin` (CORS). A page served over HTTPS needs a tile server over
  HTTPS too.
- **A key in the address.** The browser shows it to the user. Use a key that the server limits to
  the address of your app.
- **Tiles kept on the disk.** Qt keeps the tiles of each address apart, in the cache folder of the
  user.

### The countries, without a network

For an app that runs without internet access, or for a map of the world that needs no streets, set
`background` to `CountryOutlines()`. The map draws the land and the borders of the countries, from a
file that ComposeUI ships. It asks nothing of another site.

```python
import composeui as cui


@cui.define_view
class EarthquakesMainView(cui.MainView):
    app_title = "Earthquakes"
    extension = ".quakes"

    earthquakes: cui.MapView = cui.child(
        cui.MapView,
        background=cui.CountryOutlines(),
        world_longitude=160,
        point_opacity=1,
        legend_title="Depth (km)",
        points=[
            cui.MapMarker(latitude=38.3, longitude=142.4, value=29, radius=8),
            cui.MapMarker(latitude=-35.8, longitude=-72.7, value=35, radius=8),
            cui.MapMarker(latitude=3.3, longitude=95.9, value=30, radius=8),
            cui.MapMarker(latitude=-17.8, longitude=-178.2, value=600, radius=8),
        ],
    )
```

| Web | Qt |
| --- | --- |
| ![Four earthquakes around the Pacific, on a map of the countries in gray](../images/guide/map-countries-web.png) | ![Four earthquakes around the Pacific, on a map of the countries in gray, on Qt](../images/guide/map-countries-qt.png) |

- **The detail.** The borders suit a map of the world or of a continent. On a map of one country,
  they show as straight lines. The smallest countries, such as Malta or Singapore, are missing, and
  a map of a town shows only the color of the land.
- **The data.** The countries come from [Natural Earth](https://www.naturalearthdata.com/), at
  1:110,000,000, in the public domain. The browser downloads 50 kB, once.

### When the tile server does not answer

The map shows [the countries](#the-countries-without-a-network) where tiles are missing, without a
setting. The points and the areas stay in place.

- **On the web,** the page downloads the countries only once a tile fails. It asks for the tiles
  again as soon as the browser is back online, or after 30 seconds, then after longer and longer
  waits, up to 5 minutes. A tile that the server does not have, or refuses, starts no new try.
- **On Qt,** the countries also show while the tiles load, and under tiles that are partly
  transparent. Qt asks for a missing tile again a few times.

### The policy of OpenStreetMap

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

The tile server receives the IP address of the user and the area of the map that it shows. The
points and the areas are drawn on the user's machine, and are never sent to the tile server.
ComposeUI has no offline street map.

## What each backend draws

- **Qt** shows the Qt Location QML plugin in a `QQuickWidget`. PySide6 includes the plugin: no other
  mapping package, browser engine, or QWebEngine is needed. One canvas draws all the points, not a
  QML item per point: it fills each point on its own, in the order of the list. When a point has a
  text, each move of the pointer looks for the point under it among all the points, as a click does.
  The canvas draws the selected points last. An item under the canvas paints the areas, in Qt's own
  code. When an area has a text, each move of the pointer also looks for the area under it. A
  `QColorLegend` under the map shows the colors of the points' values, and another one above it
  those of the areas'. When you package the app as an executable, include `map.qml`, the Qt Location
  and Qt Positioning QML modules, and the location plugins. Include
  `composeui/webcore/static/countries.json` too, unless `background` is `None`: another item, under
  the tiles, paints the countries. A label at the bottom left shows the attribution.
- **The web** loads [deck.gl](https://deck.gl/), which ComposeUI serves itself, when the page first
  shows a map. A raster tile layer draws the streets. A polygon layer and a path layer under it draw
  the countries, when they show. A scatterplot layer draws the points on the GPU, and finds the
  point under the pointer there too, to show its text. A polygon layer between the tiles and the
  points draws the areas. The page's script finds the point clicked. A map wider than the world
  shows the world again on each side, with its points and its areas. The legends of the values are
  HTML under the map. The browser needs WebGL 2. New points or areas replace the old ones in the
  map shown, which keeps its tiles: it fits them, or keeps the viewport of the user. They also let
  the user finish a move of the map. The server sends the places of the points, their colors,
  radii and texts, and the outlines of the areas, each only when they change. So a new
  `point_opacity` sends no point, and new values at the same places do not send the places again.
  The server sends the colors and texts of the areas at each change, but not for a new selection.
  For a hexagon, it sends the number of its cell, from which the page computes the
  corners.
- **Textual** does not show a `MapView`. The other views of the app still show.

| Web | Qt |
| --- | --- |
| ![Four stations of Paris on a map in the browser, colored by their bikes](../images/widgets/MapView-web.png) | ![The same four stations on a Qt map](../images/widgets/MapView-qt.png) |

The [Uber pickups example](../../src/examples/uberpickups.py) counts
the pickups of the hour that a slider picks in hexagons
(`uv run --extra pyside6 python -m examples.uberpickups --backend qt`, or `web`). The
[world earthquakes example](../../src/examples/earthquakes/dashboard.py) shows the 5,000 strongest
of the events that its filters select, colored by their depth and sized by their magnitude. The
pointer over an event shows its magnitude, depth, and place. The
[Vélib' example](../../src/examples/velib.py) colors the districts of Paris by their share of empty
stations, under the stations in alarm.
