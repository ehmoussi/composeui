# The page's scripts

These sections cover how the scripts load, the charts, the maps, the text editor and the
notifications, and the rules of the listeners, the tables and the types.
[Design of the web backend](web-backend.md#requests-and-updates) explains the fragments and the
swaps that the scripts handle.

## How the scripts load

- **One script per domain.** The scripts are files of `webcore/static/`, in the hashed
  addresses of `page.py`:
  - `page.js` runs in the `<head>`. It applies the theme before the body paints, and holds the
    common controls, the request and session headers, the post numbers, the order of
    the answers, the loading of the libraries, and the `MutationObserver` that runs each
    script's work after a change of the page.
  - `tables.js` runs once after `page.js`, before the body: row activation, cell editing, the
    check-all box, a large table's scroll windows, and its clipboard.
  - `charts.js` loads with uPlot, `maps.js` with deck.gl, and `meshes.js` with three.js
    and `scenes.js`, once the page shows the first chart, map or mesh. three.js and `scenes.js` also
    load when a package's script first calls `loadScenes`. `widgets.js` loads once the
    page shows the first view or cell that a script of the app or of a package draws, or the first
    widget whose renderer names `page_files`.
  - `hx-sse.min.js`, an extension of htmx, loads once the page opens
    [its first stream](web-backend.md#the-stream-of-an-open-page).
- **Compressed once, kept by the browser.** `CompressedStaticFiles` (`staticfiles.py`) reads and
  compresses each file at gzip level 9 at its first request, in a thread, and keeps both forms in
  memory: about 4 MB for all of them. `GZipMiddleware` would compress a file again at each
  download: 50 ms for deck.gl. Requests that come
  while a first one compresses compress too, without a lock: the first file kept is the one that
  every later request gets. An address whose `?v=` names the content served gets
  `Cache-Control: public, max-age=31536000, immutable`, so the browser doesn't ask again. Any
  other address, such as an older page's, gets `no-cache`, so a browser never keeps new content
  under it. A weak `ETag` lets the browser keep its copy (304). A request of a range of bytes, or
  of a file outside the folder's own, goes to Starlette's `StaticFiles`, uncompressed.
- **Classic scripts, no bundler.** Each script keeps its code in a closure, and shares only what the
  others use, under `window.ComposeUI`: `dispatch`, `fetch`, `saveFile`, `onceReleased` and the
  names of the `ANSWER_SHOWN` and `BEFORE_PART` events from `page.js`, and the `sync` functions of
  `charts.js`, `maps.js`, `meshes.js` and `widgets.js`, which they add once loaded. `page.js` calls
  them from its observer. `scenes.js` adds `scenes`, which `meshes.js` draws with. A package's
  script gets it from `loadScenes` of `page.js`.
- **The library, then the script.** `page.js` loads uPlot, then `charts.js` (deck.gl, then
  `maps.js`; three.js, then `scenes.js`, then `meshes.js`), one after the other. A failed load is
  forgotten, and asked again on a later change of the page, up to five times: never as the other
  file arrives. For three.js and `scenes.js`, `loadScenes` gives one promise to all that ask: a
  failure refuses it, and the next call asks again, within the same five times. A file that arrives
  without defining its name failed too. Once all are there, each change of the page goes to the
  script before any check that a chart is shown, so a chart or a map swapped out is moved into its
  new element, or destroyed.

## Charts

- **A chart updated in place.** The figure gives the version of its JSON without the points and the
  hidden series (`data-chart-version`). When a swap brings an element of the same version,
  `charts.js` moves the uPlot chart into it, hides and shows its series, and gives it the new points
  with `setData`. The chart keeps the user's zoom and cursor, and the page skips the cost of a new
  uPlot chart. The chart follows its element's size, so it takes a new `height`. Another version
  destroys the chart and draws a new one, at the region shown. For stacked bars and stacked
  histograms, the version holds their bases and the number of their points, so that each change of
  their points draws the chart again: `charts.js` reads the bases once, when it draws them. For a
  histogram that is not stacked, the version holds where its bins end, not their heights: the chart
  takes other heights in place, and bins that end elsewhere draw it again. So does a bin that
  appears or disappears, such as an empty one on a log axis, which is not sent. Each series' `whole`
  flag, which shows its hovered values without decimals, comes with the points, outside the version.
  A series with only gaps counts as whole: its first value with decimals changes the flag, and
  doesn't draw the chart again.
- **Only the points that change.** The points are in an element of their own, beside the plot
  (`data-chart-points`). When nothing else of the chart changes, the answer swaps this element
  alone. `points_change` (`chartpoints.py`) compares the points drawn with the last ones, and gives
  how many to drop at the start and to keep, the values that change, and the points to add.
  `charts.js` changes its columns in place. The server compares the points itself, so an app has no
  method to call to add a point, and can't send a wrong change. A chart that never changes keeps no
  copy of its points on the server: its first change sends them all.
- **The number of the points.** Each change of the points has a number, and names the one that it
  starts from (`data-from`). The page can hold other points: another tab of the session got the last
  change, or an answer was lost. The chart then keeps its last drawing. The answer that follows a
  lost one brings the figure again with all its points (`show_again`). If they don't come within a
  second, the page asks for them (`askPoints`, the `points` event), also for a disabled chart. An
  answer can also swap the element several times before `charts.js` reads it, such as while uPlot
  loads: `page.js` gives each new element the one before it, and `pointsOf` reads them in order.
- **A long line that grows.** The buckets of a thinned line hold a fixed number of points, and those
  that hold a wide part of the x are cut at multiples of a width that grows by steps. A point added
  at the end changes only the last bucket, so the server reads only this bucket, and sends a few
  points. When the size or the width of the buckets grows, the server thins the whole line again,
  and most of its points go out again: with 20,000 points in the line, about once every 1,300
  points.
- **Compared with FastAPI and React.** The same chart was written by hand with FastAPI, React and
  uPlot, and measured on the same machine. This app is not in the repository. Each click on a button
  asks for one point more on each line. With 4 lines of 3,000 points, and with 4 of 20,000 points,
  both apps show the new drawing about 23 ms after the click, at the median. Before, ComposeUI took
  about 39 ms and 60 ms. ComposeUI's answer takes 1 kB, not 120 kB to 140 kB, and that of the other
  app 0.2 kB. The server's CPU time stays higher: about 3 ms and 10 ms, against less than 2 ms. A
  ComposeUI app gives its whole series at each change, and the server compares it with the last one.
- **A chart's hidden series.** uPlot hides or shows series at a click in its legend, several with
  Ctrl held. `charts.js` then posts what changed, by the series' keys, as the state wanted rather
  than a toggle. The answer always holds the figure, with the hidden series of the view: a figure
  rendered before the click, such as a job's, can arrive between the two and show the series again
  until the answer. A key that the chart no longer has, from a page not up to date, changes nothing.
  The server refuses a disabled chart's post, so the page stops the click before uPlot gets it
  (`data-chart-disabled`, outside the version): it never shows what the view does not hold.
- **A chart's region.** The page keeps the part that a chart shows (`ChartPlace.region`), ahead of
  the server: a range per axis, null while it fits the data. Each scale's range function returns
  it first (`rangeShown`), so the zoom never goes through uPlot's own, which rounds a log axis
  and can't tell a zoom from a fit. At the end of a drag, or at a double click, `charts.js` posts
  the region, one post at a time and the last one after the answer (`postRegion`). The figure
  gives the app's region in `data-chart-region`, apart from the version, with a number that counts
  the regions that the app set. A swap with the same number keeps the page's region, which the
  user may have changed since. Another number takes the app's. A post carries the number that
  the page showed: the server drops the region of an older one, because the app's came after.
- **A chart's toolbar.** The element of the plot holds what a drag does (`data-chart-drag`), also
  when the toolbar is hidden. A disabled plot takes no gesture (`data-chart-disabled`). A click on
  Zoom or Pan changes it in the page at once, and posts `drag_mode`. The server answers with the
  figure, though the page shows the mode already: an answer on its way, drawn before the click,
  would else leave the page in the other mode. uPlot has no pan. Its own drag starts in the mode
  `zoom` alone (`startZoom`), and `moveWithDrag` moves each axis by the part of the plot that the
  mouse crossed, a log axis in its logs, once per frame. It posts the region at the end of the drag.
  A swap that draws the chart again in the middle of a drag goes back to the last region that the
  server knows (`ChartPlace.settled`).
- **A chart's log ticks.** uPlot starts the ticks of a log axis at the start of its range, which
  gives ticks that are not round, or no end to them. `logTicks` gives them instead: the digits of
  each power of 10, or even steps when the range holds few of these.
- **A log axis under its bars.** uPlot can start a log axis at the lowest bar's own value, and the
  bar then has no height. With bars, the range starts at the power of 10 under the lowest one that
  the x range shows, even in part (`lowestBar`), or under a lower line.
- **A lone bar.** When all the points have the same x, uPlot widens the x range by the size of that
  x, or by 1,000 days on a time axis. A bar or a bin has a width of its own, too small to see there:
  `rangeOfLoneX` starts again from the data's x.
- **A chart's axis numbers.** uPlot's own texts round to 3 decimals: 0 for 1e-8, and the same text
  at several ticks of a narrow range. `numberTexts` writes them instead, for a chart and a heatmap,
  with up to 15 significant digits, in the browser's language. A number nearer to 0 than 0.001, or
  from 1e12, gets a power of 10, such as `1e-8`: each one on a log axis, all or none on a linear
  axis, so that its numbers compare at a glance. Where long numbers would touch along the bottom, a
  linear axis labels one tick in 2 or more, and leaves out a label that the canvas' edge would cut
  (`textsWithRoom`). The names of the categories and of a heatmap's columns follow the same rule
  (`namesWithRoom`). `numberAxisSize` gives a chart's vertical axis the room of its longest number,
  up to a quarter of the chart. Past it, on a phone, the numbers get powers of 10 when these are
  shorter. The axis narrows only with the chart: the plot would else shift under a drag each time a
  long number comes and goes.
- **A chart's colors.** The series take the stylesheet's `--cui-series-0` to `--cui-series-7`,
  a copy of `chartcolors.SERIES_COLORS` that a test checks: as CSS variables, they follow the
  light or the dark theme, as the browser or the header's Theme menu picks it, without the
  server. `charts.js` resolves them each time it draws a chart, and so does a theme's change. The
  theme's roles, such as `primary`, are for the page: in a monochrome theme, several series
  would be the same ink.
- **A chart's legend.** uPlot's legend shows each series' color in a square. A CSS border can dash
  the square, but CSS has no dash-dot style. `charts.js` puts a piece of the line in the square
  instead: an SVG with the dashes of the plot, over the area of a filled line (`lineMark`). Two
  lines can have one color, and the dashes tell them apart. Past the eighth series, dots are
  triangles, in the plot (`paintDots`) and in the legend (`triangleMark`). uPlot draws no legend
  on its canvas, so `composePng` draws the legend of the PNG that the page saves: each line's mark
  without its area, the dots' square or triangle, in as many rows as the names need
  (`pngLegendRows`). Each row past the first makes the image taller.
- **A chart's dots.** uPlot puts all the dots of a series in one path, then paints all their rings
  over all of them: in the middle of a dense cloud, the rings hid every dot. Its large path also
  took the canvas 160 ms for 50,000 dots without a graphics card, and 1 s on a HiDPI screen, of
  two canvas pixels per page's pixel. `paintDots` paints each dot, ring included, over those
  before it, as Qt does. The canvas paints them one by one, unless they are so many that they
  would cover the plot side by side: about 700 dots in a chart of the default size, and 1,000 on a
  HiDPI screen. `paintManyDots` then computes the pixels in arrays, from the pixels of one dot,
  and puts them on the canvas as one image: 50,000 dots take about 10 ms, and 45 ms on a HiDPI
  screen. This time grows with the plot's size too, for each series, so a few hundred dots on a
  large chart stay with the canvas. Of the dots at the same pixel, only the last one is painted:
  it hides the others. No value is left out of the data that the cursor, the zoom and the legend
  read. A dot is opaque, as a series' color is.
- **A chart's bars.** The server places the bars: the JSON of a chart holds each bar series'
  offset and width (`ChartView.bar_slots`), and the room between two bars' x. A series of
  another kind takes no room, so a line stands at the categories, over the bars. Without
  categories, `charts.js` adds half of that room to each end of the x range, so that the first
  and the last bar show whole. A zoom shows as it is.
- **A chart's stacked bars.** The server sends each stacked bar series its bars' bases
  (`ChartView.stack_bases`), by the points it sends, and each y axis how far its stacks reach,
  which its range takes in: uPlot fits a series' own values, which the legend keeps. The bars'
  builder draws each from its base (its `y0` and `y1` facets), and the hover shows no dot on a
  stacked bar, which would stand at the series' own value. Textual's plotext has no base:
  each bar goes from 0 to where it ends, the stack's last series first, which the others then
  cover.
- **A chart's histograms.** uPlot's bars' builder takes one width for all the bars of a series,
  at most the room between two x: it can't draw bins of different widths. The server sends each
  histogram where its bins end (`ChartView.bin_ends`), by the points it sends, and never thins
  them: a bin left out would be a hole. `binPaths` in `charts.js` draws a rectangle across each
  bin, and the x range takes the last bin's end in. uPlot fits a y range to the points in the x
  range only: on a zoom, a bin that starts left of the view would lose its top. `reachAcross` keeps
  the x range that uPlot sets first, and widens each y range to the bins that reach into it, those
  of a hidden histogram aside.
  A bin holds the cursor from its start to its end (`binAt`, as `ChartView.bin_at`): the legend
  shows that bin, not the point nearest the cursor, which can be the next bin's start. A
  histogram that overlays another (`ChartView.overlaid`) gets its opacity, which the script mixes
  into its fill.
- **Points at the same x.** uPlot takes one list of x for all the series. Its own `join` keeps one
  point of a series at each x, the last. `joinPoints` in `charts.js` gives a repeated x a row for
  each point instead. As `join` does, it writes `undefined` in a row where a series has no point.
  uPlot also stops at the first point at the x where the range ends: it then doesn't draw the
  others, nor fit the y ranges to them. `reachLastPoints` makes the range end just past such an x,
  by about 2 parts in 10^16, while uPlot looks for its points. It then puts the end back, which the
  image's address and a move read. uPlot still places the mouse in the longer range:
  `valueAtPosition` stops a clicked or selected x at the end, so that the app gets the data's x. At
  the cursor, `nearestAlongY` finds the nearest of the points at the same x, from the base of each
  bar in a stack. A step line shows the last of them, whose value it holds. uPlot's bars are at most
  as wide as the room between two x, so a bar series with a repeated x would not show: `barPaths`
  then draws rectangles, as for a histogram (`boxPaths`). `byRow` puts the bases and the bins' ends,
  which the server sends by the series' own points, in the chart's rows.
- **A line whose x are not ascending.** uPlot takes the points by ascending x, and would join them
  so: a circle would be a zigzag. The server sends the points of a line in the order of the data.
  `joinPoints` sorts them for uPlot. For a line whose x are not ascending, it also gives the row of
  each point, in the order of the data, which `chartData` keeps in `ChartSpec.orders`. `linePaths`
  then draws this line and its gaps itself, in that order. uPlot would cut a gap out of the whole
  height of the plot, with the other parts of the line there. `lonePartRows` shows as a dot each
  part narrower and lower than a pixel. `areaPath` winds the outline of each run of points one way,
  so that the areas under a closed curve add up. At the cursor, `nearestBranch` finds the pass of
  the line nearest along the y. `reachAcross` widens the y range to the segments that cross the x
  range without a point in it. The server thins a line whose x only increase or only decrease, and
  sends another one whole: a bucket of its points can hold any part of its shape.
- **A line's gaps.** uPlot cuts at least a pixel out of a line at each gap whose two sides fall on
  different pixels: a long line with many small gaps would fall apart. `drawnGaps` in `charts.js`
  gives uPlot only the gaps wider than a pixel. A step line holds its value up to a gap, but uPlot
  starts each gap at the last point: `drawnGaps` starts it at the gap's own x. uPlot's path ends at
  the last point of the line, so `sortedLine` extends it to a gap that ends the line. The server's
  thinning of a long line (`_thin` in `chartpoints.py`) keeps the widest gap within each bucket,
  with the point on each side of it. With the bucket's extremes alone, the gap would reach from one
  to the other. It also keeps the gaps at the two ends of a bucket, which can go on far past it: a
  step line holds its value up to one.
- **A line zoomed far.** The canvas makes each dash of a line, those out of the plot too. Between
  two points zoomed a thousand times, a line has tens of thousands: each drawing took up to 0.2 s.
  With more, the canvas drew a solid line. Zoomed ten million times, a line's points are so far away
  that Chromium could draw only a part of the line and of its area. `addTrimmed` and `addArea` give
  the canvas only the part in the plot. `addTrimmed` starts each piece where the pattern of the line
  that uPlot draws starts again, so that the dashes between two points stay in place when the plot
  moves. uPlot merges the points of a column of pixels when there are many: `mergedLine` merges them
  too, so that the dashes of a dense line fall in the same places.
- **The area of a line that turns back.** `areaPath` gives the canvas an outline for each run of
  points between two turns. The canvas takes a time that grows with the square of the outlines that
  cross: with 20,000 turns, more than a second. Past 1,000 outlines, `columnsArea` paints the area
  in columns a pixel wide instead, each as high as the line goes in it. The edge of the area can
  then be a pixel off, but not the line.
- **A line's points alone.** A line can't show a run of points narrower than a pixel between two of
  the gaps that `drawnGaps` keeps. `lonePoints` shows it as a dot. It counts in pixels, not in
  points, so that a small gap on each side of a point leaves the line whole. For a step line, it
  counts up to the gap after the run, where the value held ends.
- **A chart's horizontal bars.** `charts.js` turns the x scale upright (uPlot's `ori: 1`,
  with `dir: -1` for the first category at the top) and the y scale along the bottom, and puts
  their axes at the left and the bottom. uPlot's bars' builder then draws the bars along the y,
  from the same facets. uPlot gives a left axis a fixed width: `fittedAxisSize` measures its
  widest value, so that a category's name shows whole. A click posts the pointer's height as
  the x and its left offset as the y. The rest of `charts.js` names the scales as before: the
  x range, the region, and the image's address stay those of the x.
- **A chart's bounds.** `charts.js` wraps each scale's range function last, so that an axis'
  bounds (`Axis.minimum`, `Axis.maximum`) win over the bars' 0 and the reference lines. Only the
  region wins over them. New bounds clear it in the core (`_fit_new_bounds`).
- **A chart's times.** A time axis' values are seconds since 1970, in UTC, on every backend.
  The page shows them in UTC whatever the browser's time zone: uPlot's `tzDate` and the legend
  read them as `Etc/UTC`. So a naive `datetime`, which the core takes as UTC, shows as the app
  wrote it, as Qt (`DateAxisItem(utcOffset=0)`), Textual and matplotlib show it. The server
  sends how precise the times are (`time`: `day`, `minute` or `second`), which the legend shows.
- **A pie chart.** uPlot draws x against y and has no pie, so the server draws a pie chart as
  an SVG, from the slices' places that the core computes, and the page loads no script for it.
  A slice's arcs go in two halves: one arc from a point to itself draws nothing, so a slice of
  a whole turn needs two. Its colors are the theme's CSS variables, in the order of the
  series of `charts.js`. Its Save Image is a `GET` form that names the format: `charts.js`,
  which makes a chart's link follow its select, loads only for a uPlot chart.
- **A heatmap.** uPlot draws no cells. `charts.js` gives it the ends of the columns and of
  the rows as data, which the scales fit exactly, and paints the cells in a draw hook, in the
  colors that the server sends (`HeatmapView.cell_colors`). With `show_values`, the server also
  sends each value's color (`inks`), and the script writes a value only where it fits its
  cell: only the page knows the cell's size in pixels. The server sends every value's text,
  also when the cells write none: the legend shows the hovered cell's, which `cellAt` finds as
  `HeatmapGrid.cell_at` does. A swap keeps the region: the core clears it as the cells' edges
  change (`_fit_new_cells`). A click
  posts its point in the axes' values, and the server finds the cell.

## Maps, the text editor, and notifications

- **A map's points.** The server computes each point's color (`map_marks`), as it does a heatmap's
  cells, and sends `null` in place of the colors, the radii or the texts when all the points share
  the default: for points without data, it sends only their coordinates and the opacity. `maps.js`
  puts `point_opacity` in the alpha of each color, not in the layer's `opacity`: deck.gl applies a
  gamma to that one, and the points would differ from Qt's. deck.gl writes the hovered point's text
  as its tooltip's `text`, never as HTML. The legend is HTML under the canvas, as a
  `ColorLegendView` is.
- **A map's areas.** The server sends each area that is not a hexagon as its polygons, already cut
  at the date line (`MapPolygons`), with all their digits. `maps.js` gives deck.gl's polygon layer a
  piece per polygon, with the index of its area, for its color and its text. For a click, the page
  posts only the place: the server finds the area itself (`area_at`), as Qt does.
- **Hexagons by their number.** An area of a `HexagonGrid` holds a `MapHexagon`: the number of its
  cell, and the hexagons round the world (`columns`). The page gets the number, not the six
  corners, and `hexagonOf` in `maps.js` computes the corners as `MapHexagon.pieces` does. For the
  2,250 hexagons of the Uber example, a new hour sends 17 kB compressed, colors and texts included.
  A hexagon that the date line cuts, or one of a second grid on the same map, is sent as polygons.
  `area_at` compares cells too, so a click selects the hexagon that counted the place.
- **The parts of a map.** Three parts of a map grow with its points and areas: the outlines of the
  areas, the places of the points, and the marks of the points, which are their colors, radii and
  texts. Each part is in an element of its own (`data-map-part`), which an answer leaves out when
  the change keeps it. A new opacity brings none of them, and new values at the same places bring
  the marks alone. When a map comes without a part, `page.js` moves the element of the map shown
  into the new map before the swap. `maps.js` then keeps what it read from it. So for new values,
  deck.gl computes the colors again, but not the triangles of the areas.
- **What a change costs.** For 40,000 points with a text each, the server answers a new opacity in
  2 ms with 0.8 kB compressed, against 224 ms with 1 MB for the whole map. It answers new values in
  about 100 ms with 340 kB, against 229 ms with 1 MB. In headless Chromium, the page shows the new
  opacity 16 ms after the click, against 274 ms, and the new values after 130 ms, against 282 ms.
- **How the server compares the parts.** An app gives new points at each reading, also at the same
  places. So the renderer reads the points once per list, and compares their coordinates and their
  marks with a digest of the last ones. For the outlines, it compares the objects, which
  `attrs.evolve(area, value=...)` keeps, and hexagons by their numbers. The center and the spans
  that the page fits (`MapView.point_bounds`) are computed again only for other places or outlines,
  or another `center` or `world_longitude`.
- **The number of a part.** The marks go with the places by their index, and the colors of the areas
  with the outlines. So `data-map` (`parts`) and the element of each part (`data-number`) hold the
  same number, which counts the changes of the part. A page can have an older part: an answer goes
  only to the tab that asked, while the tabs of a browser share a session. `maps.js` draws no area
  until the numbers of the outlines match, and no point until those of the places and the marks do.
  If a number still differs after 1 s, it posts the `parts` event, whose answer brings the map with
  its three parts. A disabled map takes this event too, but refuses the user's clicks and moves. A
  map built again with its page keeps the number of a part, or takes a new one if the part changed
  meanwhile, as another tab can still have the older one. An answer without a part that its map
  needs does not show before its turn (`lacksMapPart` in `page.js`).
- **A map's selection.** The indexes of the selected points and areas are in an element of their own
  (`data-map-selected`), beside the map's. When only the selection changes, the answer swaps this
  element alone, and `maps.js` gives deck.gl new layers for them. The other layers stay, so a click
  does not load the tiles again. The page finds the clicked point itself, from the coordinates, with
  the same rule as Qt (`pointAt` in `maps.js` and in `map.qml`): deck.gl would read the pixels of
  the graphics card. The page posts the index and the place of the point. The server compares the
  place with its own point at this index, and selects nothing when they differ, not even the area at
  this place: a job can have changed the points since the page drew them.
- **A map kept across the swaps.** A swap gives the map a new element. `maps.js` moves the `Deck`
  into it, with the same tile layer, which holds the tiles loaded, and new layers of points and
  areas. A change of any other field of the view is taken in place too. deck.gl listens to the
  pointer on its parent, not on its canvas. So the parent is a `<div>` of the script's own, which
  moves with the canvas: a drag that new points interrupt goes on. The hovered text is hidden, as
  its point or its area can be gone.
- **Tiles that fail.** `maps.js` shows the countries (`static/countries.json`, made by
  `scripts/countries.py`) under the tiles once a tile fails, not before: a map whose tiles all
  come does not download the countries. When their file does not load, the script asks for it
  again after 0.5, 1 and 2 seconds. A failure of the network, or an answer 429 or 5xx, starts
  a timer. At its end, or when the browser is back online, the script marks the failed tiles in
  deck.gl's tile set (`setNeedsReload`), which loads them alone again. deck.gl's public way,
  `updateTriggers`, would load all the tiles shown.
- **The user's viewport or the app's.** The page posts a drag or a turn of the wheel 0.15 s after
  its last step, so new points can come before the server knows it. The page then keeps the user's
  viewport. The viewport's number in `data-map` (`number`) counts the times that the app changed
  `center` or `zoom`, as the number of a chart's region does. At another number, the page shows the
  server's viewport. The page sends the number back with each move, and the server drops a move of
  an older number, which came before the app's change. A disabled map always shows the server's
  viewport.
- **A map's viewport.** `maps.js` gives deck.gl `normalize: false` and `repeat: true`. By default,
  deck.gl raises the zoom until the world fills the height, but not at a new width: the zoom of the
  fit would then depend on the order of the events. By default, deck.gl also draws the world once,
  from -180 to 180, without what is across the date line from the center. `maps.js` keeps the center
  in the world itself, because deck.gl does not with `normalize: false`.
- **A text editor's Copy all and Save.** `page.js` copies the `<textarea>`'s value, and saves it
  as a file made in the page (a `Blob` URL with the `download` name of `export_filename`), not by
  a route of the server. The field posts an edit after a pause, or as it loses the focus, and a
  download carries no number that would put it after that post: one from the server could overtake
  it. The `Blob` URL is a top-level download, not a fetch, so the page's policy allows it.
- **A text editor's colors.** The `<textarea>`'s own text is transparent, over a `<pre>` that shows
  the text: a `<textarea>` can't color its text or highlight a search's matches, which the Custom
  Highlight API draws in the `<pre>`. Both have the same font, line height and padding, and
  `page.js` gives the `<pre>` the field's scrolling. Typing writes the new text in the `<pre>` at
  once, plain. The answer to an edit's post brings the `<pre>` alone, colored for the text posted
  (`WebTextEditorRenderer.dispatch`), never the field. `page.js` keeps it only while its text is the
  field's: the answer to an older edit is replaced by the plain text, until the next answer. The
  numbers of the lines are a third `<pre>`, at the left. Each line of the text under the field, and
  each number, is a block: in a narrow frame, where the field and that text wrap at the same places,
  `page.js` gives each number its line's height, again when the field's size changes (a
  `ResizeObserver`) and after each swap. The renderer keeps the colored lines of the last text it
  rendered: a page load colors them again only for another text, language, or read-only state, as a
  read-only text of 1 MB takes about 2 s.
- **A text editor's Tab.** `page.js` inserts the spaces with `document.execCommand`, so that
  the browser's undo takes them back and the field posts them as it posts typing. Escape, then
  Tab, lets the browser move the focus, so that the keyboard can leave the field.
- **The system's notifications.** The notification bar carries what `page.js` needs as data
  attributes: the number, title and text of the last message for the system (number 0 if none), the
  permission the server knows, and a count of the app's asks. The bar keeps that message after it
  clears its own: an information goes after 5 s, and a tab behind can poll once a minute. `page.js`
  keeps the last number and count that it saw, from the page's load: a new number shows the
  browser's notification if the tab isn't in front, and a new count asks the permission. Between two
  answers, only the last message counts. A reload shows and asks nothing again, and so does a woken
  session's page, which reloads ([`page_tag`](web-sessions.md)). The ask runs as the answer to the
  click's post arrives: a browser can ask only within a short time of a click, so a slow callback
  may ask nothing, and the permission stays `ASK`. The page posts the permission to the bar's widget
  route at its load and after an ask, only when it differs from the server's. It doesn't watch the
  permission's `change` event: headless Chromium fires none, so no test could check it, and the next
  load reports the change.

## Widgets of an app's own script

`WebWidgetRenderer` shows a view defined with a `WebWidget`, and `widgets.js` calls its script.
[Writing a JavaScript widget](../user-guide/javascript-widgets.md) gives what the script gets.

- **The script's element is never swapped.** An answer that swapped it would end the widget, with
  what the user did in it. The view's values go beside it, in a hidden element for each field. An
  answer swaps only the elements of the fields that changed. `widgets.js` sees a new element, reads
  its JSON, and calls `update`. An element of its own holds the view's visibility, its tooltip and
  whether it is enabled. `widgets.js` copies the first two to the root, as no answer swaps the root
  either, and gives the third to the script as `view.is_enabled`.
- **One element for each field, not one for all.** The page can drop an answer that a later one
  overtook, or lose one. Each field's element follows the rules of every swap: the marks of a lost
  answer go again (`_part_marks`), and an older answer never replaces a newer value.
- **A form row.** The script's element is a group that the row's label names, as a script can draw
  several controls. No answer swaps it, so the view's own element also holds the ids of the label,
  the help and the error, and whether the value is refused. The script doesn't get the fields of
  `FormRowView`. It doesn't get those of the view replaced that a study leaves out either
  (`_kept_fields`): some name the server's folders. Such a field goes to the script once a class
  with a script declares it again.
- **`set` posts as a typed text does.** The element of a `JS_TWO_WAY` field is a hidden text field
  with `data-typed-text` and a pause of 0 (`data-moved-pause`). `page.js` then sends one value at a
  time and the last one always, sends it before the post of a click, several fields in the order of
  their edits, and again after a post that failed. The field is of the type `text`, not `hidden`:
  the default value of a `hidden` one changes with its value, so `page.js` would not see that it was
  edited.
- **`emit` posts each event apart.** A signal marked `JS_EVENT` has no element in the page: the
  widget names those that the script can emit in `data-events`. Each `view.emit` is a post, as a
  click is. It takes its number after the values set before it, which `page.js` sends first. It
  doesn't go again after a post that failed: the app could count a click twice.
- **The views in a widget.** The renderer draws each in a place of its own (`data-cui-view`), in a
  hidden store beside the script's element, and the script moves the places. An answer swaps a view
  by its id, so each place must stay in the page. Before the page's `MutationObserver` does anything
  else, `keepViews` puts in the store each place that the script took out, and leaves a comment in
  its stead. The place goes back once the comment is in the page again. The place of a view that the
  app hides gets `data-cui-view-hidden`: `hidden` is the script's. The observer ignores what a
  script draws, but not what changes in a place. A layout that is disabled or hidden is swapped with
  its views. Here, the script's drawing would go: each view is swapped in its place
  (`refresh_attribute` of `WebWidgetRenderer`).
- **The server checks each value.** `cattrs` converts it to the type of the field. It converts too
  much: `"3"` and `3.5` give an `int`. So the renderer writes the value as JSON again, and refuses
  the post when the two differ. The answer is 400, whose text `widgets.js` writes in the console.
- **The states of a widget.** It is `loading` until its `mount` is over, then `shown`. `failed` and
  `removed` are final. A widget that leaves the page while its script loads never draws. One that
  leaves during its `mount` ends once `mount` gives its `remove`. The fields that change during
  `mount` go to `update` after it.
- **The cells of a table.** `Column.web` gives a `WebCell`, and the table's renderer writes the
  value as JSON beside the cell's text. The table is swapped whole at a click on a row, so
  `widgets.js` moves the drawing of a cell gone to a new cell of the same script, value and text. It
  does so in the page's `MutationObserver`, before the browser paints. One import serves all the
  cells of a column. While the app doesn't agree to what the script needs, the cells are text cells,
  and the log gives the line to copy.
- **The cells that a script edits.** A hidden field beside the drawing holds the value and posts
  it, as a `JS_TWO_WAY` field does (`set_field_html`). A table changes its rows at any moment, so
  the field's id names the record, not the row: a number, never given twice (`_row_names`). A row
  keeps its number while it shows the same object. The new record of an edit takes the number of
  the old one before the callbacks' rows are named, wherever they put it. For a new object,
  `detail_key` tells which record it is, else the other cells of the row. Rows that look alike then
  get new numbers when one of them comes, goes or moves: a value on its way is refused, rather than
  given to another record. `page.js` keeps by that id a value that the server doesn't have yet, and
  `widgets.js` keeps the drawing. The server finds the row again by its name, only among the rows
  shown.
- **What an edit of a cell draws.** The edit's row alone, as a check box's does (`_drawing_row`),
  so that a drag sends little. The rows then keep their version, and the page's other rows still
  act. The whole table comes back when the edit changes more than the row's cells: the styles of
  the other rows, the row's widgets or its detail (`_beside`). A swap takes the drawing out of the
  page for a moment, which ends a drag. So `page.js` refuses the parts that hold a pressed cell
  (`heldCell`), names their answers as lost, and asks for them at the release. The focus goes back
  to the drawing after the swap. `data-own-events` on the cell keeps its clicks and its keys from
  the row, until the script fails.
- **The theme.** Only the page knows it, so `widgets.js` gives `is_dark` itself. The server refuses
  a field with the name of something that the page gives (`_GIVEN_BY_PAGE`). `page.js` calls
  `followTheme` when the user picks a theme, and `widgets.js` listens to the browser's preference. A
  view and an editable cell get an `update`. Another cell has none, so it gets its text back, then a
  new drawing.
- **What a script needs beyond the policy.** `page_policy` (`headers.py`) opens the page's policy to
  the app's `WebSettings.page_needs`, once for all its sessions: a browser takes the policy with the
  page, and can't have one per widget. The renderer compares the needs of each `WebWidget` with it.
  When one is missing, the element has no `data-script`, so `widgets.js` draws nothing and the
  server's message shows. The check is at the drawing, not at the start: an app can import a
  package for one of its widgets and never show the others. `WebMapRenderer` compares the `site` of
  a `TileServer` in the same way. When it is missing, the map gets no tile address and draws the
  countries.
- **A file that doesn't load.** `widgets.js` asks for the script or the stylesheet again after 0.5,
  1 and 2 seconds, each time at another address (`?retry=1`): a browser can keep a failed import at
  its address. A widget that shows later goes on from the last address. It doesn't ask again for a
  script whose own code is wrong, such as a syntax error or an error as it runs. A file that the
  script imports itself keeps its address, so it may not load again.
- **The files of a package's web renderer.** `WebFiles` (`pagefiles.py`) writes their addresses in
  the root tag, as `data-page-files`, so that an answer that brings the first widget brings them
  too. `widgets.js` loads each list once, and runs nothing else: htmx and the custom elements do the
  rest. An address holds a digest of the folder's path, not a view's key: two renderers that name
  one script of a folder have one address for it, and the page runs it once. A second run would
  fail, as an element can't be defined twice. When a script doesn't load, the page hides the HTML
  behind a message. The next widget that needs the files asks for them again, and brings the others
  back. When the app doesn't agree to their `needs`, `data-page-files` is empty: the page shows the
  message, and the server refuses the events of the widget and of the views in it
  (`has_agreement`).
- **The files.** `GET /_composeui/widget-files/{key}/{name}` (`widgetfiles.py`) serves a file of the
  folder of a `WebWidget`, a `WebCell` or a renderer's `WebFiles`, once Python builds it. It
  refuses a hidden file, a file whose type isn't in
  a short list, and a path or a link out of the folder. The browser asks for the file again at each
  page and gets 304 when it didn't change: an address with a version would not reach the files that
  a script imports by their relative path.

## Listeners, tables, and types

- **The order of the listeners.** Listeners of one event and phase run in the order they were
  added, and `tables.js` adds its after all of `page.js`'s. `page.js`'s captured Enter
  dispatches `activate`, which selects a row, before `tables.js` activates it. A cell's Escape is
  captured: else the sidebar's Escape in `page.js` would first move the focus, and the cell
  would post the text typed.
- **A text field's posts.** A renderer marks a text field with `data-typed-text`, and `page.js`
  decides when it posts. 300 ms after the last key, `page.js` sends the field a `typed` event.
  htmx posts on it, and `page.js` names the post `input`. A text, number or parsed field
  (`data-live-text`) posts at once instead: its text is one short line. The other fields keep the
  pause. A text area and a text editor post their whole text, and an editor's answer colors it
  again. A path field's callback can read the file system, and a date half typed is no date yet.
  While a post waits for its answer, no other one follows a key: the last text goes after the
  answer. After an answer to a new text that took more than 100 ms, its swap included, such a
  field waits 300 ms too. Without that wait, a table of 2,000 rows that follows a value freezes
  the page for 3 s while the user types a word of 10 letters. With it, the page freezes for less
  than 1 s. It also waits while an input method composes a character, or a word on a phone.
- **A text field left.** As the user leaves the field or presses Enter, a copy of the field, a
  hidden `<input>`, posts the text as `change`. A copy also posts the text not sent yet before any
  other post that carries a number, such as the one of a shortcut, and before Save's form. So the
  text leaves before the click, also while the field waits for an older answer, and the server
  never runs the click with the older text. The copy stays in the page until its answer shows, also
  when another answer replaces the field meanwhile. The browser's own `change` is not enough: a
  field swapped in as the user types has none, and a swap that takes away the field typed in sends
  one. So `page.js` also listens to `focusout` and Enter, and posts one `change` per edit.
- **A password's text.** The server never sends it (`WebPasswordInputRenderer`), as OWASP's ASVS 5.0
  (14.2.6) asks to return only the sensitive data that the app needs. The field comes empty. While
  the server has a text, it has the mark `data-entered`, and its placeholder says so. The first key
  removes the mark. A field with the mark posts its `change` without a text, so that the end of an
  edit doesn't empty the server's text.
- **A password's field that an answer replaces.** `page.js` puts the text typed in the new field,
  and keeps it shown or hidden, while `data-text-version` is the same. A new version means that the
  app set another text: the field then comes empty, unless the server didn't get the text typed yet.
  A disabled field comes hidden, as its button can't hide it. It takes the text only when the
  server has it, so that the page shows no text that the app never got. The script sets the field's
  value, not its attribute, which would show the text in the page's markup. The copy that posts the
  text is a hidden `<input type="password">` for the same reason.
- **A table's search.** A renderer marks the search above a table with `data-typed-text` too,
  without `data-live-text`: it posts 300 ms after the last key, as `search`. New rows swap the whole
  table, its search included, and the text typed stays. As the server does nothing at the end of its
  edit, the search posts no `change`. Only a text that the server may not have yet goes, at once,
  when the user presses Enter, leaves the search or empties it.
- **A table's filter editor.** The server gets what the user fills in only with "Add". When an
  answer brings the whole table, `tables.js` puts the page's own form in place of the new one, and
  the focus back where it was in the form. It does so only while both have the same
  `data-filter-editor`, which changes as the editor opens again, and with the table's columns,
  headers and texts.
- **A number or a date left.** The field's `data-finished-text` says that its text changes once it
  is left. In a decimal field, `page.js` writes a comma as a point before it posts the text, so the
  point shows even when the network loses the answer. The browser also sends `change` and `focusout`
  when the user goes to another window. `page.js` then posts no `change` for such a field, whose
  text the answer would replace: the edit ends once the user is back and leaves the field.
- **A field that refuses its value, outside a form.** The server draws it with `data-refused` and
  `aria-invalid`. `page.js` takes both away at the first key, without a swap that would move the
  caret. The server draws the field again once the user leaves it.
- **An end of edit without an answer.** When the network fails, the page can't tell whether the
  server got the `change`. Before its next post, it sends the `change` again, with the number of the
  first one (`lost`). The server knows the numbers that came (`PostOrder.take_over`). It ends the
  edit only if that number never came. Otherwise, it only sends the field again. An answer can bring
  the field before that, such as with a dialog that opens again. While the server still has the text
  from before the failed post, the field keeps the text typed. An error of a proxy (above 500)
  counts as no answer.
- **A text field swapped in.** An answer can bring the field that the user types in, when the app
  sets its text or changes a view around it. The user can also press Enter in a field outside a form
  that refuses its value: the answer brings the field with its mark. Such an answer knows only the
  posts up to its own number (`X-ComposeUI-Post`). When the user typed or posted another text since,
  `page.js` puts it in the new field, and the server gets it next. The server renders the text that
  the user typed, also one half typed, such as `-`: the value's own text would erase it. A page that
  loads shows the value (`WebRenderer.page_loads`).
- **A slider's moves.** A slider's handle posts as a text field does, its value as its text, and
  has the same rules for a click and for a swap. `data-moved-pause` gives its pause, 150 ms
  (`DRAG_REPORT_DELAY_MS`) after the last move. As the user releases the handle, or moves it with
  a key, it posts without the pause, but still one post at a time for each handle: a key held down
  doesn't fill the line of posts. Each post of a range slider holds both ends.
- **A range of rows.** A click dispatches `activate` with `extended` in its detail, true when Shift
  is down. For Shift+Space on a row, `tables.js` dispatches it, once for a key held down, and stops
  the page's scroll. `tables.js` then adds `extended` to the row's post. The server knows the row
  clicked last, not the page: a large table's page holds only a window of rows. The press of a
  Shift+click would select the text between the two clicks. In a table that selects several rows
  (`aria-selected`), `tables.js` refuses that press, and gives the row the focus that the press
  would give.
- **A row opened from an older page.** A click selects its row before `tables.js` posts the row's
  opening, and a selection's callback can give the table new rows meanwhile. The row's index, or its
  position in a large table, then names another row. Each table's `<tbody>` carries the version of
  its rows (`data-version`), which the view counts up with each new `rows` or order, and the opening
  posts it. The server opens the row selected when the version posted is older: the selection
  follows its row. The opening of a cell's field (`start_edit`) posts the version too, with a digest
  of its row's cells (`data-cells`). The server refuses an older version, unless the row still holds
  these cells: no field opens in another row, and a job that changes other rows stops no edit. A
  double click posts the version that its first click saw. Its second click selects nothing: in a
  table that selects several rows, it would take back the selection of the first, and after new
  rows, it lands on another row. `tables.js` stops it on `window`, before `page.js`'s listener on
  the document posts its selection. When the table moved between the two clicks, with the same rows,
  the second click selects the row now under the pointer, which the double click opens. On a slow
  network, the user can click the row again, later than a double click, before the first answer
  shows. That click posts the same index and version as the first. A `TableView` ignores it if the
  rows are new since: the first click selected the row. A large table finds the row again by its id
  (see the next item).
- **A click on an older order of a large table.** The page can still show the rows before a sort,
  a filter or new data, whose answer is on its way. A click posts its row's position with the
  version of the rows shown. The renderer keeps the ids of the last 16 windows of rows that it
  drew, so it finds the row that the user clicked, then the row's position now
  (`_clicked_position`). The ids stay on the server: in the markup, they would make each answer
  larger. When the row isn't shown any more, or is unknown, the server selects nothing and sends
  the rows again. A table that selects one row then clears its selection: the next click, such as
  on a button, must not act on the row selected before.
- **Types without Node.** The scripts carry JSDoc types. `make js-check` checks them with
  TypeScript's compiler, a binary, in strict mode, with `noUncheckedIndexedAccess`: an element read
  from an array or a map may be missing (`js/tsconfig.json`). `js/composeui.d.ts` declares the
  globals, the JSON of a chart and of a map, what `page.js` adds to a request of htmx, and the
  page's own events; `make web-deps` downloads the declarations of htmx and uPlot beside it. The
  bundles of deck.gl and three.js have none: their classes are unchecked. A JSDoc cast, such as of
  `event.target`, is not checked: it says what the page holds. The command also checks
  `docs/_static/images.js`, the script of the docs' images.
