# Changelog

The notable changes of each release of ComposeUI. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow
[Semantic Versioning](https://semver.org/). Before 1.0, a minor version can break the API.
The API is the names in the `__all__` of each module of `composeui.core`, which the
[API reference](https://ehmoussi.github.io/composeui/api/) shows,
[those that the author of a widget uses](https://ehmoussi.github.io/composeui/technical-guide/extending.html#the-names-that-you-can-use),
and those of `composeui.testing`.
The other names, those of the backends' modules included, can change in any release without an entry
here.

## [Unreleased]

### Added

- With `SelectionMode.MULTIPLE`, Shift+click selects the rows of a table from the row clicked last,
  on Qt, Textual and the web. Shift+Space does the same by key. Before, only a `SourceTableView` on
  Qt and Textual did.
- `PasswordInputView`, and `FormPasswordInputView` in a form, take a password or a token: dots
  replace the text, and a button shows it. A study never holds the text. On the web, the server
  never sends it to the page: after a reload, the field says "Already entered". See
  [Password](https://ehmoussi.github.io/composeui/widgets/text-number-and-date-fields.html#password).
- The `invalid_text` of a form row replaces the message of a number, date or parsed field that
  refuses its value, such as `invalid_text="From {minimum} to {maximum} fins"`.
- A page can hold a `Router`: its pages have routes such as `results/charts`, and on the web
  addresses such as `/results/charts?run=42`. Their entries show in a second row, below those of the
  main pages. With three layers of pages or more, one breadcrumb replaces the inner rows, and a
  click on the title of an inner page lists the pages beside it. `PageNavigation.TOOLBAR`,
  `BREADCRUMB` and `NONE` on the router inside the page choose another display.
  `Router.current_path` gives the whole route shown. See
  [Pages inside a page](https://ehmoussi.github.io/composeui/widgets/organizing-the-window.html#pages-inside-a-page).
- `field` declares a child view with its place in its parent and in a study:
  `log: cui.ConsoleView = cui.field(cui.ConsoleView, fill=True)`. Its options `fill`, `stretch` and
  `omit` work together, and replace `attrs.field` with the metadata `FILL`, `STRETCH` and `OMIT`,
  which still works. After `from composeui import *`, it hides the `field` of `attrs`. See
  [Child views](https://ehmoussi.github.io/composeui/user-guide/building-views.html#child-views).
- `address_views` of a `MainView` or a `PageView` names the views whose state the page's address
  holds on the web, such as filters, tabs, and a table's sort: a copy of the address opens the same
  view. On every backend, a `LinkView` whose `query` has their keys sets them. See
  [Links that keep the state](https://ehmoussi.github.io/composeui/widgets/organizing-the-window.html#links-that-keep-the-state).
- On the web, a script of the app or of a package can draw a view:
  `define_view(renderer_key="my_app.dial", web=WebWidget(folder=..., script="dial.js"))`. The script
  gets the view's fields, and can change those marked with `JS_TWO_WAY`. It can emit a signal
  marked with `JS_EVENT`, such as for a click, with `view.emit(name, value)`. The view can hold
  views of ComposeUI, such as a chart in a card that the user moves: `view.views` gives the script
  an element for each one. A script can also draw the field of a form row. A subclass of a view of
  ComposeUI, such as `FormSliderView`, shows as that view on Qt and Textual. A script that needs
  more than the page allows, such as images of another site, says so with `PageNeeds`, and
  the app agrees in `WebSettings(page_needs=...)`. A script can also draw the cells
  of a column of a `RecordTableView`, such as a small curve, with
  `Column(..., web=WebCell("my_app.line", folder=..., script="line.js"))`. Qt and Textual show the
  cell's text. In an `editable` column, the script also changes the value, with
  `cell.set(value)`. Both scripts get `is_dark`, to follow the page's theme. See
  [Writing a JavaScript widget](https://ehmoussi.github.io/composeui/user-guide/javascript-widgets.html).
- On the web, a renderer class of a package can add scripts and stylesheets to the page, with
  `page_files = WebFiles(folder=..., scripts=("knob.js",))`. The page loads them when it shows the
  first widget that needs them. See
  [Add scripts to a web renderer](https://ehmoussi.github.io/composeui/technical-guide/extending.html#add-scripts-to-a-web-renderer).
- A package outside ComposeUI can add a backend, with an entry point of the `composeui.backends`
  group: `--backend tk` then starts the app on it. An app gives its own widget for that backend with
  `define_view(..., others={"tk": "my_app.tk_widgets:TkAngle"})`. Any release of ComposeUI can break
  such a backend. See
  [Add a backend from another package](https://ehmoussi.github.io/composeui/technical-guide/extending.html#add-a-backend-from-another-package).
- An app can show a view with its own Qt and Textual widgets, without a package to install:
  `define_view(renderer_key="my_app.angle", qt="my_app.qt_widgets:QtAngle",
  textual="my_app.textual_widgets:TextualAngle")`. `web` can name a renderer class in the same way.
  Each module is imported only on its backend. See
  [Give a view your own Qt and Textual widgets](https://ehmoussi.github.io/composeui/technical-guide/extending.html#give-a-view-your-own-qt-and-textual-widgets).
- `composeui.testing` has ready-made tests for a widget of your own that shows a value, or rows that
  the user selects: they run on Qt, Textual and the web. They check, for example, that the widget
  shows what the app sets, that a disabled widget takes no change, and that, once the app gave
  other rows, a click selects the row now shown at its place. Install them with the `testing` extra.
  See
  [Test your widget](https://ehmoussi.github.io/composeui/technical-guide/testing-a-widget.html).
- The base classes of a widget's renderers, `QtWidgetRenderer`, `TextualWidgetRenderer` and
  `WebRenderer`, are public, with the names that a subclass uses, such as `_connect`. A change of
  one gets an entry here. See
  [The names that you can use](https://ehmoussi.github.io/composeui/technical-guide/extending.html#the-names-that-you-can-use).
- On Qt, a view of another package that draws with OpenGL can share an app with a `MeshView`, on the
  same page or on another one. A Qt app now imports the packages of its views before its first
  widget, so that a package can choose how Qt uses OpenGL. Before, such a view could fail once a
  mesh was shown. With `needs_opengl = True` on the view's renderer, the window no longer disappears
  and comes back when the user first opens the view's page. See
  [Add a widget from another package](https://ehmoussi.github.io/composeui/technical-guide/extending.html#add-a-widget-from-another-package).
- On the web, a package can show its own 3D scene, such as a CAD part, with the 3D drawing of
  `MeshView`: smooth faces, lines, dots, labels, clicks, a text at the mouse and a saved image. Its
  web renderer gives the data with `data_at`. See
  [Show a 3D scene](https://ehmoussi.github.io/composeui/technical-guide/extending.html#show-a-3d-scene).
- A `BlankDialogView` holds any view with only the buttons that the app declares, or none, on every
  backend. Escape closes it, unless `can_dismiss=False`. See
  [Blank dialog](https://ehmoussi.github.io/composeui/widgets/dialogs.html#blank-dialog).
- A `ProgressDialogView` shows how far a long task has gone, such as an import, and keeps the user
  from using the app meanwhile. `Task.show_progress` opens it once a run has taken 0.3 s, moves its
  bar, and closes it as the run ends. Its Cancel asks the run to stop. See
  [Progress dialog](https://ehmoussi.github.io/composeui/widgets/dialogs.html#progress-dialog).
- A `Model` with data of its own can write and read it apart from the main thread, so that Save,
  Open and the autosave don't freeze the window. Its `data_writer` copies the data, and returns what
  writes the copy. Its `data_reader` reads the file, and returns what replaces the data. See
  [Write and read your own data without freezing the window](https://ehmoussi.github.io/composeui/user-guide/saving-and-loading-state.html#write-and-read-your-own-data-without-freezing-the-window).
- A form, content or blank dialog can give its content more room, such as for a table of many
  columns or a chart: `qt=QtDialog(size=(900, 600))` is the size that it opens at on Qt,
  `textual=TextualDialog(width=140)` its columns on Textual, and
  `web=WebDialog(width=PageWidth.WIDE)`, `FULL` or a number of pixels, its width on the web. On Qt,
  `size=(900, None)` sets the width only: the dialog is as high as its content. Before, it was at
  most 100 columns wide on Textual and 32rem on the web. See
  [Dialog width](https://ehmoussi.github.io/composeui/widgets/dialogs.html#dialog-width).
- `max_height=400` stops a form, content or blank dialog at this height, in pixels, on every
  backend. Its text and its view then scroll between its title and its buttons. See
  [Dialog height](https://ehmoussi.github.io/composeui/widgets/dialogs.html#dialog-height).
- On Qt, an app sets the size that its window opens at:
  `qt = QtWindow(size=(1200, 800))` in its `MainView` subclass. The user can still make the window
  smaller. Before, only a larger least size opened it larger. See
  [The window's size](https://ehmoussi.github.io/composeui/user-guide/main-view.html#the-window-s-size).
- `MainView.app_status` says what the app does now, such as "45 %", before the app's name in the
  title of the browser's tab, and of the window on Qt. The user reads it while the tab or the window
  is behind another. See
  [The app's status](https://ehmoussi.github.io/composeui/user-guide/main-view.html#the-app-s-status).
- `MapView.point_opacity` sets the opacity of a map's points, on Qt and the web. With 1, each point
  has the color that the legend gives to its value. By default, the points stay translucent, at
  0.55, as before.
- The user selects points on a `MapView` with a click, on Qt and the web. Give each `MapMarker` a
  `key`, such as a record's id, and the map a `selection_mode`. `selected_keys` holds the keys
  selected, which a table can share as its `selected_ids`, and `selection_changed` emits them.
  `point_clicked` emits the point clicked. `points_of` takes the keys from a column with `key=`.
  See [Select points](https://ehmoussi.github.io/composeui/widgets/maps.html#select-points).
- A `MapView` shows areas, such as towns or plots of land, colored by value, on Qt and the web.
  `areas_of("towns.geojson", key="code", text="name", values=...)` reads them from GeoJSON, and
  `MapView.areas` draws them under the points. They have their own color scale and legend
  (`area_color_scale`, `area_legend_title`), and a text on hover. `area_clicked` emits the area that
  the user clicks, and `selection_mode` lets the user select it, as a point.
  See
  [Areas colored by value](https://ehmoussi.github.io/composeui/widgets/maps.html#areas-colored-by-value).
- `MapView.background` takes a `TileServer`: another server of map tiles than OpenStreetMap, such as
  a company's own, with its attribution, on Qt and the web. See
  [Another tile server](https://ehmoussi.github.io/composeui/widgets/maps.html#another-tile-server).
- `MapView.background` also takes `CountryOutlines()`: the land and the borders of the countries,
  for a map of the world without any network request, on Qt and the web. See
  [The countries](https://ehmoussi.github.io/composeui/widgets/maps.html#the-countries-without-a-network).
- `HexagonGrid` counts points in hexagons of a fixed width, for more points than a map can show one
  by one. `count` gives the count of each hexagon, and `areas` the areas that `MapView.areas` draws,
  on Qt and the web. The Uber example shows all the pickups of an hour with it, not a sample. See
  [Points counted in hexagons](https://ehmoussi.github.io/composeui/widgets/maps.html#points-counted-in-hexagons).
- `MapView.world_longitude` sets the longitude at the middle of a map of the world, on Qt and the
  web, such as 160 for the Pacific. It applies when the points spread over more than half of the
  world. Without it, as before, the middle follows the points, and can move far when a filter
  changes them.
- `MeshView.undeformed` draws the mesh before its deformation beside the deformed one, in grey, on
  Qt and the web: the user sees how far each part moved. `UndeformedEdges()` draws its edges, and
  `UndeformedSurface()` its surface, translucent. Each has an `opacity`. The automatic fit and the
  preset views then fit both. See
  [Deformation](https://ehmoussi.github.io/composeui/widgets/meshes.html#deformation).
- A `ColorScale` can space its values by their logarithm, with `spacing=LogSpacing()`, or
  `SymlogSpacing()` for values of both signs. With `bands=8`, it shows 8 plain colors in place of
  a gradient, and with `is_inverted=True`, it starts with its last color. These options apply to
  tables, maps, heatmaps, meshes, their legends and their saved images, on every backend that shows
  them. The new `ColorPalette` names the colors of the scales, with three new ones: Cividis, Inferno
  and a gray scale. See
  [Logarithm, bands and inverted colors](https://ehmoussi.github.io/composeui/widgets/color-scales.html#logarithm-bands-and-inverted-colors).
- `ColorScaleForm` lets the user choose the palette, the spacing, the bands and the inversion of a
  color scale, on every backend. `ColorScaleDialog` shows it in a dialog that a button of the app
  opens. A study saves these choices. See
  [Let the user choose the colors](https://ehmoussi.github.io/composeui/widgets/color-scales.html#let-the-user-choose-the-colors).
- `Mesh.from_vtk` takes a dataset of blocks: a `vtkMultiBlockDataSet`, a PyVista `MultiBlock`, or a
  `vtkPartitionedDataSetCollection`, which VTK's reader of Exodus files gives. Each block becomes a
  group of the mesh, and the blocks share the points that have the same coordinates and values.
  Before, it raised a `TypeError`. See
  [Blocks of a VTK dataset](https://ehmoussi.github.io/composeui/widgets/meshes-from-other-libraries.html#blocks-of-a-vtk-dataset).
- On the documentation site, a click on an image opens it in a popup, where the wheel, the + and -
  keys or the buttons change its size, and a drag moves it.

### Changed

- On Qt and Textual, File's Save and Open no longer freeze the window while they write or read a
  large study. After 0.3 s, a dialog with Cancel shows. A canceled Save leaves the file as it was,
  and a canceled Open keeps the study shown.
- On the web, the page shows a dialog once File's Save or Open has taken 0.3 s, the upload included.
  Its Cancel stops the upload. What the user changed in another tab while a study opened no longer
  goes into the study just opened: a notification says that it was not done.
- **Breaking:** `max_upload_size`, `max_study_size` and `min_free_disk` are settings of the web
  server, no longer of the main view. Give them to the app:
  `run(..., web_settings=WebSettings(max_upload_size=200 * 1024 * 1024))`. A main view that still
  sets one raises a `TypeError`.
- **Breaking:** `RendererType` is no longer an enum, as a package can add a backend.
  `RendererType.QT` and a loop over `RendererType` work as before. `RendererType["QT"]` doesn't:
  write `RendererType.QT`. A type checker no longer knows that a backend is one of three: a
  function that ends with `assert_never` must give other backends an answer.
- **Breaking:** `RendererContainer.render` is gone. Its `render_view` builds the widgets and shows
  the view.
- **Breaking:** A field's `converter` also runs when code or the user sets the field, before its
  validators. Before, it ran only as the view was built: with `converter=int`, `view.count = "7"`
  kept the text. The field's signals report the converted value. A converter that changes its own
  result, such as one from millimeters to meters, now also changes a value that code sets already
  converted: give the field the value to convert. A study that opens keeps its values as they were
  saved. A field with an `on_setattr` of its own runs only that, as before.
- **Breaking:** On Textual, a widget of an app or a package no longer posts the messages that its
  class and its bases define, such as `Input.Changed`, while code sets a field of its view, nor do
  the widgets inside it. The view's callbacks run for the user's changes only, as on Qt. A widget
  that changed a part of itself as it heard its own message must do so in the renderer's handler, or
  in a `watch_` method.
- On Textual, an app shows ComposeUI's colors, black and white as on the web, in place of Textual's
  blue and orange. Thin frames replace the gray blocks of the fields, the buttons and the expanders,
  and a collapsed expander of a list takes three lines, not two. Without a `Theme` too, the app
  starts in `app-dark`, and the command palette adds `app-light` to Textual's own themes. With a
  `Theme`, the page is now `base_100`, as on the web, not `base_200`, which Textual no longer reads.
  A frame of the `INFO` tone takes the theme's `info` color, not `primary`. See
  [Give the app its own colors](https://ehmoussi.github.io/composeui/user-guide/apps-look.html#give-the-app-its-own-colors).
- A view takes a long list of numbers or texts about 10 times faster, also as a study opens.
- A study with a large table opens about a third faster, and one with a long list of numbers three
  times faster.
- **Breaking:** A router that an app already has inside a page now shows the entries of its pages,
  below those of the main pages, and `navigation` is `PageNavigation.AUTO` by default, not
  `TOOLBAR`. Set it to `PageNavigation.NONE` to keep them hidden. `navigate` on such a router also
  shows the page that holds it, and the two routers share one `current_query`. When the user comes
  back to this page with its entry, it opens on its first inner page, not on the last one shown. A
  page with two routers, and a `SIDE_LIST` router inside a page, raise `ValueError`: put the second
  router in a tab.
- **Breaking:** `SourceTableView.selected_ids` is no longer a `list`, but a sequence that keeps the
  two ends of a range of rows, not each id. A loop, `len`, `in`, an index, a slice, `+` and `==`
  with a list work as before. `isinstance(ids, list)` is now false, and the sequence has no `copy`
  method. For these, and for a function that takes only a list, such as `json.dumps`, write
  `list(table.selected_ids)`. `selection_changed` emits the same sequence: a callback with type
  hints takes a `Sequence[int]`, not a `list[int]`. A million rows selected with Shift+click no
  longer take 70 MB of memory.
- **Breaking:** A slider raises `ValueError` for a `value` that the app's code sets out of its
  `minimum` and `maximum`. Before, the slider showed the nearest limit, and the app kept the other
  number. To set such a value, change the limits first. When the code sets a limit that leaves the
  value out, the value moves to that limit. So a reactive method that reads the value, then sets
  such a limit, raises `ReactiveLoopError`: read the value after. A slider built without a `value`
  starts within its limits, such as at 5 for a `minimum` of 5: its `value` was 0. Open moves a saved
  value out of the limits in the same way, and warns of it, as of the other values that no longer
  fit. This applies to `SliderView`, `FloatSliderView`, `RangeSliderView`, `FloatRangeSliderView`,
  and their form rows.
- **Breaking:** `Mesh.from_pyvista` is removed: call `Mesh.from_vtk`, which takes a PyVista dataset
  with the same `groups` and `fields`. A boolean array that `groups` doesn't name becomes a field of
  0s and 1s, and an array of complex numbers a field of two components. To leave them out, give
  `fields` the names of the fields to keep.
- **Breaking:** A subclass of a view that gives a field another default must write its type, such as
  `maximum: Optional[int] = 120` in an `IntInputView`. Without the type, `maximum = 120` raises a
  `TypeError` as Python reads the class. Before, the value was ignored. An `attrs.field(...)`
  without a type raises an error too: before, the typed fields of the same class could be ignored.
  The class variables, such as the `route` of a page, still need no type. See
  [Change a default in a subclass](https://ehmoussi.github.io/composeui/user-guide/building-views.html#change-a-default-in-a-subclass).
- **Breaking:** `MainView.qt`, a `QtWindow`, holds the sizes of the window on Qt. It replaces the
  `minimum_width` and `minimum_height` fields of the main view: write
  `qt = QtWindow(minimum_size=(900, 600))` in the class. Code can no longer change the least size
  while the app runs. A main view that still sets one in its class raises a `TypeError`.
- **Breaking:** `web`, a `WebPage`, holds how the web shows a page or a main view. It replaces their
  `width` and `has_card`: write `web = WebPage(width=PageWidth.WIDE, has_card=False)` in the class.
  A subclass that sets `web` replaces the whole `web` of its base class: a subclass of
  `DashboardView` that sets only `has_card=False` is no longer wide. A view of the app can no longer
  be named `qt` in a main view or a dialog, `textual` in a dialog, nor `web` in a main view, a page
  or a dialog. A class that still sets `width` or `has_card` raises a `TypeError` when the app
  builds it.
- **Breaking:** A view class that gives its fields a default without `@define_view` raises a
  `TypeError` when the app builds the view. Before, its fields were ignored. Add
  `@cui.define_view` above the class.
- **Breaking:** `MapView.background` replaces `MapView.tiles`. Write `background=None` for
  `tiles=False`. Leave out `tiles=True`: a map shows OpenStreetMap by default.
- **Breaking:** A map shows the countries where its tiles are missing, such as without a network, on
  Qt and the web. Before, the points showed on a gray background. A Qt app packaged as an executable
  must include `composeui/webcore/static/countries.json`, as it does `map.qml`.
- On the web, Ctrl+C on more than 100 rows of a `SourceTableView` sends their text to the browser in
  pieces. The server no longer holds the whole text. A million rows of two columns took 125 MB.
- **Breaking:** On Qt and Textual, a click on the widget of a table's cell, such as a button, a link
  or a check box, no longer selects or deselects its row, as on the web. Before, a click on a row's
  "Delete" button also selected that row in place of the user's, or deselected it in a table that
  selects several rows. A `cell_clicked` callback that reads `selected_rows` must use the row that
  the signal emits instead.
- In a `SourceTableView` on Qt and Textual, Shift+click after a click that deselected its row
  deselects the rows from it. Before, it selected them.
- On Textual, a `TableView` or a `RecordTableView` with `SelectionMode.MULTIPLE` shows the rows that
  the app's code selects faster. With 1,000 rows, it takes about 0.05 s instead of 11 s.
- On Textual, a `TableView` or a `RecordTableView` of thousands of rows sorts, searches and shows
  new rows faster. With 20,000 rows of 5 columns, a click on a header takes 1.4 s instead of 3.9 s,
  and new rows take 1.4 s instead of 2.7 s. An app that starts with a `RecordTableView` of 10,000
  rows shows them after 1.6 s instead of 5.2 s.
- On Textual, a `ListView` of many records shows a record added, moved or removed faster. With 1,000
  records, each change takes about 0.25 s less.
- **Breaking:** A number or date field refuses a value out of its `minimum` and `maximum` on every
  backend, and a text that isn't a number or a date. The text stays in the field, the form row says
  why, such as "At least 5", and `form.is_valid` is `False`. A field outside a form shows as
  invalid, without a message. Before, only Textual marked the field, and the form passed. A form
  that must accept such a value needs wider limits, or none. See
  [Values that a field refuses](https://ehmoussi.github.io/composeui/user-guide/forms.html#values-that-a-field-refuses).
- **Breaking:** The `value` of a number field is `None` for a text that isn't a number, such as "-"
  or "1e", also while the user types: a callback of `text_edited` must handle `None`. Before, it
  kept the last number read. A date field gives `None` once the user leaves it on a text that isn't
  a date. Before, it showed its last date again.
- **Breaking:** On Qt, an `IntInputView` gives the app a number typed out of its limits, as the
  other backends do. Before, it refused the key, or showed its last number again. Read
  `form.is_valid`, or compare `value` with the limits, before the app uses it.
- **Breaking:** A `FormParsedInputView` shows "Not a valid value" for a text that its `parse` can't
  read, and `form.is_valid` is `False`. Before, the form passed without a check of the app's. That
  check still comes first, so an app that has one changes nothing. A `ParsedInputView` outside a
  form shows as invalid, without a message.
- On Qt, when a callback of a check box, a switch, a slider, a radio group, a drop-down list, an
  expander, a sidebar or tabs raises an error, the callbacks connected after it no longer hear of
  the change, as on Textual and the web. The error is still reported. The reactive methods that read
  what these callbacks change run once, after the last one. Before, they ran at each change.
- On the web, a `ChartView` whose `series` change follows them faster: the server sends only the
  points that change, not all of them. These are the points added at the end, those that a moving
  window adds, or the values that fill the gaps of a study's curve. With 4 lines of 3,000 points, a
  point more on each shows after 23 ms, not 39 ms, and the answer takes 1 kB, not 120 kB. The app
  sets its `series` as before. The first value of a series with only gaps no longer draws the chart
  again when it has decimals.
- On the web, a page that updates by itself, such as during a job, says when it may be out of date:
  after 5 requests in a row without an answer, about 8 seconds, or once one waits 30 seconds. The
  notice goes once the server answers. Before, only an action of the user without an answer showed a
  notice. A 404 of a proxy whose server is gone, such as Traefik's, now counts as no answer, for an
  action too.
- On the web, the server tells an open page when another session writes to a `shared` database, or
  when a job that has run for 2 seconds reports something or ends. The write shows after about 0.1
  s, not up to 2 s, and a page that waits sends almost no request. An app changes nothing. Such a
  page keeps a connection open, three per browser at most, and a browser opens only six to one
  address. If several apps share one address, serve it over HTTP/2, or their pages can wait for each
  other (see
  [Deploy behind nginx](https://ehmoussi.github.io/composeui/deploying/deploying-behind-a-proxy.html#deploy-behind-nginx)).
- On the web, three.js draws a `MeshView` in place of vtk.js. The browser downloads 0.14 MB for it,
  once, instead of 0.67 MB. Without a graphics card, a mesh of 414,000 triangles with its edges is
  drawn in 0.19 s instead of 0.23 s. The mouse moves the mesh as before. The edges can differ by a
  part of a pixel, and the browser needs WebGL 2.
- On the web, the page uses htmx 4, which shows a large change sooner. In a table of 10,000 rows, a
  click on a row shows after about 0.5 s, not 1 s. An app that only uses ComposeUI changes
  nothing.
- **Breaking:** The scripts and the HTML of a web renderer of your own must follow
  [what htmx 4 changes](https://four.htmx.org/docs/#migrating-from-htmx-2x-to-4x). Its events have
  other names, such as `htmx:after:process` for `htmx:load`, and an element no longer takes the
  `hx-` attributes of the one around it. The page also changes what it reads (see
  [Move a web renderer to htmx 4](https://ehmoussi.github.io/composeui/technical-guide/extending.html#move-a-web-renderer-to-htmx-4)).

### Fixed

- On the web, a dialog stays open when the user closes the browser's file chooser without a file.
  Before, a dialog with a file field closed, and lost what the user had typed.
- A form, content or blank dialog longer than the screen scrolls its text and its view, and keeps
  its title, the message of its checks and its buttons shown. Before, OK was off the screen on Qt,
  and at the end of the scroll on Textual and the web. On Qt, a dialog with a long table and no
  size of its own now opens as high as the screen. See
  [Dialog height](https://ehmoussi.github.io/composeui/widgets/dialogs.html#dialog-height).
- File's Open tells the user of a file that it can't read, such as one without the permission,
  instead of raising an error.
- On Textual, a closed `ComboBoxView` narrower than its choice stays on one line, and cuts the
  choice with "…". Its open list shows it whole. Before, it took several lines, and moved what was
  below it. A `MultiComboBoxView` shows the "…" too.
- On Textual, a `ComboBoxView` with `stretch=0` in a row is as wide as its longest choice, at most
  as its row. Before, it always took the whole row, and hid the views after it.
- On Textual, a `MultiComboBoxView` with `stretch=0` in a row is as wide as its open list, also
  while it is closed, at most as its row. Before, its open list was as narrow as its title, and hid
  its choices.
- On Textual, a drop-down list, a `CheckListView` or a `RadioGroupView` directly in a column with
  `stretch=0` no longer widens the column to the whole row, which hid the views after it. Nor does a
  `CheckListView` with `stretch=0` in the row itself.
- On Textual in a dark theme, the label of a chart's reference line no longer shows on a
  white block, where a line without a color had a white label.
- A study saves a view that a class makes itself, in a field with `init=False`. Before, Save left it
  out, and Open kept the values of the study before.
- Save and the autosave no longer write a study with a value that its field's type refuses at Open,
  such as a grid of numbers in a field typed `list[float]`. The file stays as it was, and the log
  names the field. Before, the user learned it at the next Open, with the work lost. The
  notification now says "Can't save the study: an internal error occurred." This check runs in a
  thread, behind the dialog of a long save: a large table doesn't freeze the window.
- When Open refuses a study because a field can't take its value, the log names the field, such as
  `form.diameters`. Before, nothing did.
- A study saves NumPy's numbers, such as the `int64` that `argmax` gives, NumPy's arrays of numbers
  or texts, and a `set`. Each one opens as the type of its field. Before, Save raised `TypeError`,
  and on Qt the window closed without asking about the unsaved changes.
- A `SqliteTable` writes NumPy's integers, 32-bit floats and truth values as numbers. Before, SQLite
  got their bytes, without an error, and a query didn't find them. A row written before keeps its
  bytes: write its value again.
- As it starts, an app logs a warning for each field that can hold a value that a study can't, such
  as a dataframe. While a field holds one, Save and the autosave tell the user in a short
  notification, the log names the field, and New, Open and Exit ask before they discard the changes.
  Before, the error named no field, on Qt the window closed without asking, and on Textual the
  autosave could stop the app.
- When the validator of a view's field refuses what the user enters, the widget shows the view's
  value again, the log has the error, and the app goes on. A text being typed stays until the user
  leaves the field or presses Enter. Before, Qt kept the refused value on the screen, Textual
  stopped the app, and the web answered with an HTTP error 500.
- On the web, a link that downloads the study (`/_composeui/state`) shows a page with Save's message
  when a field holds a value that a study can't. Before, it answered with an HTTP error 500.
- A range slider or a date range whose field's `converter` changes what the user enters shows the
  value that the app has, as the other fields do. Before, Qt and Textual kept the user's on the
  screen. When the converter gives back the value from before, `value_changed` no longer emits.
- A table whose `selected_rows` has a `converter` selects on the screen the rows that the converter
  gives, and `selection_changed` emits them. Before, it emitted the user's rows, and Qt and Textual
  showed them. A `TreeView` whose `selected` has one does the same with its node.
- A splitter's `sizes`, an expander's or a sidebar's `is_expanded`, a `TabView`'s `current_index`
  and a tree's `expanded` do the same with their `converter`: the screen shows what it gives, and
  the signal no longer reports a change that it undoes. Before, the signal gave the user's value,
  and the splitter and the tree could show it. So an app can keep one node of a tree expanded at a
  time. On Qt and Textual, a tree also finds the nodes of the `search` that its `converter` gives.
- A chart's or a heatmap's `region`, a chart's `hidden_series`, a map's `center` and a mesh's
  `camera` do the same on Qt and the web, as does the `drag_mode` of a chart or a heatmap on Qt.
  Before, the screen kept the user's zoom, place or camera, and the signal reported a change that
  the `converter` had undone. So an app can keep the start of an axis in sight. On Textual, the
  `scheme` of a `ThemeMenu` does the same.
- On the web, a `MeshView` keeps the details of a mesh far from the origin, such as in geographic
  coordinates. At 6,860,000 m, it rounded each point to half a meter.
- On the web, a mesh shows the `camera` that a `camera_changed` callback sets. Before, the page kept
  the user's.
- On Qt, a console opened after `show_line`, such as one in a tab not opened yet, shows the line.
  Before, it could stay out of sight.
- An arrow key moves the border of a splitter whose `sizes` has a `converter` that rounds, such as
  to quarters of the width, to the next sizes that the converter gives.
- The `selected_changed` callback of a `CheckListView` or a `MultiComboBoxView` can change the list
  that it gets, such as sort it, as that of a table's `selection_changed`. Before, it raised
  `TypeError`.
- On Textual, the search of a `TextEditorView` keeps its place when a change of the text removes
  every match, then another brings them back, as on Qt. Before, it went back to the first match.
- On Qt, a `text_edited` or `text_changed` callback can change the text of a `TextEditorView` that
  has a `language`. Before, the app could crash when the user pressed Enter or pasted several lines.
- On Qt and Textual, a `text_edited` or `text_changed` callback that corrects the text of a
  `TextAreaView` or a `TextEditorView`, such as to write it in capitals, keeps the caret at its
  place, and Ctrl+Z undoes what the user typed with its correction. Before, the caret went back to
  the start, so "abc" became "CBA", and Ctrl+Z did nothing.
- On Qt, a text field or a text area that the app disables or hides while the user types in it emits
  `editing_finished`, as the number and date fields do. Before, the app never heard of the end of
  the edit.
- On Qt, a field inside a widget of an app or a package no longer reports the value that code sets
  as the user's, when its renderer connects it with `_connect`. Before, only the signals of the
  widget itself were blocked.
- On Qt, a widget of an app or a package shows the view's values from the start, also when the
  `render` of its renderer doesn't call `refresh`. Before, it showed its own default until each
  field changed.
- `CheckBoxView.shows` and `Task.disables` set their views again once the app puts back a view that
  it took out of the window. Before, these views no longer followed the box or the condition.
- On Textual, the reactive methods run for a change that the user makes in a dialog, or in another
  view that a click or a reactive method showed. Before, such a change set the field, but the
  methods that read it never ran.
- On the web, a `ChartView` with many dots follows a slider faster: two charts of 50,000 dots in all
  change about 6 times per second instead of 3, on a computer without a graphics card. The middle of
  a dense cloud of dots shows its dots. It looked empty, because the rings around the dots hid them.
  Each dot is now drawn over those before it, as on Qt.
- On Qt, the web, and in saved images, the names of a `ChartView`'s categories along the bottom no
  longer cover each other. Where they would touch, the axis writes one name in 2 or more, and all
  the bars stay. On Qt and the web, the names left out come back when a zoom or a wider window gives
  them room. The names of a `HeatmapView`'s columns do the same.
- On Qt, a `ChartView` of lines or dots with categories shows the names of the first and the last
  category. Long ones were left out, because they passed the ends of the axis. The axis now has at
  least half a category of room at each end, as on the web. With bars too, a long first name can
  start under the left axis.
- On Qt, a text shows its `&` on a button, a check box, a radio button, a row of a check list, a
  menu, an action, a page's entry, a tab, an `ExpanderView`, and in the title of a `Frame` or a
  `GroupFormView`. Before, a button "R&D" showed "RD": Qt took the `&` for the mark of a shortcut's
  letter, and on Windows and Linux Alt+D clicked the button, or a switch. The `shortcut` of an
  `ActionView` still gives it its keys. A text "&File" shows its `&` too, and makes no Alt+F.
- On Qt, a `ChartView` and a `HeatmapView` show their title, and the titles and units of their axes,
  as they are. A `ChartView` shows the names of its series so too. Before, "a <b> c" lost its "<b>":
  Qt took it for HTML. Several spaces in a row showed as one.
- On Textual, the legend of a `ChartView` names stacked bars and histograms in the order of its
  `series`, as Qt and the web do. Before, it named them from the last to the first, and an axis
  whose bounds left out some of the bars could stop the app with an `IndexError`.
- The saved image of a chart, a pie chart or a heatmap shows a `$` in its texts as it is. Before,
  "US$ against CA$" showed "againstCA" as a formula, and a text such as "$\frac$" raised
  `ValueError`. The legend of the image also names a series or a slice whose name
  starts with "_".
- On Qt, an axis of a `ChartView` or a `HeatmapView` shows its unit as the app gives it, and its
  numbers in that unit, as Textual and the web do. Before, Qt scaled both by thousands: 5,000 m²
  showed as 5 "(km²)", and 40,000 kPa as 40 "(kkPa)". An axis in seconds no longer switches to ms.
  Where long numbers along the bottom would touch, Qt writes one in 2 or more. A heatmap writes its
  numbers in full too: 1,000,000,000, not "1e+09".
  A log axis without a unit no longer shows a factor in its label, such as "(x1e+09)".
- On the web, the New, Open and Save buttons of a disabled File menu show as disabled. Before, they
  looked enabled, and a click on one did nothing.
- On Textual, the shortcuts of the actions of a disabled `Menu` do nothing, as on Qt and the web.
  Nor do those of a `ToolBar` that is disabled or hidden, or in a container that is. Before, such a
  shortcut ran its action. The entries of a table's disabled `row_menu` can't be picked either.
  Ctrl+Q quits the app as before, also while its File menu is disabled.
- On Qt and Textual, a hidden form row or `LogView` no longer shows its message. Before, a check
  that failed while the row was hidden showed the message alone, without its field.
- On Textual, a check box or a switch without `text` shows whole, with a block of color beside it
  while it has the focus. Before, "…" replaced its right side, and nothing showed the focus. The
  same goes for a choice with an empty label, in a check list or a radio group side by side.
- On Textual, a radio group that has the focus always shows which button the keys are on. Before, it
  showed none until the first arrow, which went to the second button. When a pick changed the
  `values` of its own group, Space could then stop the app. A radio button held down with the mouse
  no longer draws a frame that moves the others.
- On Textual, when two actions share a shortcut, the footer names the action that the shortcut
  runs. Before, once a job or an opened study disabled the other action, or its menu, the footer
  could still name that action.
- On Qt, Escape closes the menu of a table's row while its `row_menu` is disabled, and the menu of a
  `MenuButtonView` disabled while it is open. Before, only a click outside closed them.
- On Textual, a `MarkdownView` shows the HTML in its text as text, as Qt and the web do. Before, it
  left out the tags, and a whole paragraph that started with one: `Vec<int>` showed `Vec`.
- On Textual, a view added to a `ListView` after one that Textual doesn't show, such as a web-only
  view, shows its content. Before, a `MarkdownView` could stay empty.
- On Qt, the app can change the view of a record that a `ListView` no longer shows, such as from a
  job that ends later. Before, it raised `RuntimeError`.
- On Qt, Tab goes through the records of a `ListView` in the order shown. Before, Tab reached a
  record added after the window showed only after all the other fields, and a moved record at its
  old place.
- On Qt, an app no longer crashes, in rare cases, some time after a `MeshView` was removed, such as
  with its record in a `ListView`. The view now also frees what it had on the graphics card.
- On Qt, a `MeshView` and its mesh no longer stay in memory once the view is removed.
- On Qt, Tab goes in the order shown through the fields of a tab or a page opened later, and the
  filters added to a table. It does so too for the choices of a `RadioGroupView` or a
  `CheckListView` once the app changes them or their orientation. Before, Tab reached them only
  after all the other fields of the window.
- On Qt, a `MeshView` shows the whole mesh when its deformation grows after the user turned it.
  Before, the part that came nearer to the viewer was cut.
- On the web, a map shows its points and its streets on both sides of the date line. Of two points
  at the longitudes 170 and -170, it showed only one. A map wider than the world shows the world
  again on each side, and its points too.
- On the web, new points replace the old ones in the map shown. Before, each change built the map
  again: it went blank, then drew its streets again, and stopped a move of the user. A change of the
  map's other settings keeps the map too. When the app gives `center` or `zoom` another value, a
  move that the user made just before no longer replaces it.
- On the web, a change of a map sends its points only when they change. A new title or
  `point_opacity` sends none of them, and new values at the same places do not send the places
  again. For 40,000 points, the server answers a new title in 3 ms with 0.8 kB compressed. Before,
  it sent the whole map, in 224 ms with 1 MB.
- On the web, a map keeps the focus of the keyboard as its points change. Before, the arrow keys and
  `+` and `-` stopped working until the user went back to the map.
- On the web, a map takes the first click or tap after the page opens, and one held for up to 2
  seconds. It dropped those longer than a quarter of a second, often the first one.
- On the web, a map that shows most of the world keeps the zoom that fits its points. The zoom could
  change from one opening of the page to the next and leave points out, and the map jumped at the
  user's first move. When the map is taller than the world, its background now shows above and
  below.
- On the web, when the drawing of a view raises an error, the next answer brings the other changes
  of that click. Before, the page never showed them. When the view can't be drawn again, a
  notification says that part of the page shows its previous values, and the page updates it once it
  can.
- On the web, a field of a view that a script draws can hold a number that isn't finite, such as a
  NaN for a missing measure: the script gets `null`, as for a table's cell. Before, the page
  couldn't open or reload. A field can hold NumPy's numbers and arrays, and a `set`, too.
- On the web, a `TableView` with `editable_columns` can hold NumPy's numbers. Before, the page
  couldn't open.
- On the web, Open no longer keeps the whole study file in memory, also while it asks whether to
  discard the unsaved changes. A study of 300 MiB whose data is in the model's database took 300 MiB
  of memory, and now takes about 2 MiB. Before, a study of several GiB could stop the app, and the
  unsaved changes were lost.
- On the web, a field that the server drew again just after the user selected its whole text lost
  the selection: "3" typed over "345" gave "3345". The new text now replaces the old one.
- In a table that selects several rows, a double click now selects or deselects its row once, as a
  click does, on the web and in a `TableView` on Textual, as on Qt. Before, its second click undid
  the first: a double click on a row that was not selected opened it, or showed its cell's field,
  but left it not selected.
- On Textual and the web, a double click on an editable cell no longer edits another row's cell when
  the first click's `selection_changed` callback moves the rows. It now edits nothing, as on Qt.
- On Qt, a click opens or expands its row, in a table with `activates_on_click` or
  `expands_on_click`, also when the `selection_changed` callback gives the same rows again. Before,
  it only selected the row. A click also opens its row once when the `row_activated` callback gives
  new rows. Before, it could open it twice.
- On Qt, a click in a table that shows no row, such as one whose search finds nothing, does nothing.
  Before, it raised `IndexError`, which could stop the app.
- On Qt, a double click on a button or a link in a table's cell no longer opens its row, as on
  Textual and the web. A double click on another cell edits it, or opens its row, also when the
  first click's `selection_changed` callback gives the same rows again. Before, it did nothing the
  first time.
- On the web, a table's search keeps the text that the user types while the table's rows change,
  such as in a table of measures that the app updates each second. Before, each change of the rows
  erased the keys typed in the last 300 ms.
- A filter by a whole number too large for the table's source, such as `9999999999999999999` with a
  `SqliteSource` or a `DataFrameSource`, keeps the right rows. The source raised an error, and the
  table then showed all its rows under the filter.
- On the web, the editor of "+ Filter" above a table keeps what the user fills in while the table's
  rows change. Before, each change of the rows emptied the editor, and moved the focus to it while
  the user typed elsewhere.
- On the web, a click that selects a row of a long `TableView` or `RecordTableView` no longer moves
  the page. Before, the row clicked could leave the screen.
- On the web, Ctrl+C in a `SourceTableView` writes the clipboard again after a copy that the server
  refused, such as in a disabled table, or whose answer the network lost. Before, each later copy
  left the clipboard as it was, until the page was loaded again.
- On the web, a hidden `SourceTableView` refuses a click, a sort or a search that still arrives,
  such as one the user made as a job hid the table. Before, the click selected its row, and
  `selection_changed` was emitted.
- A `RecordTableView` refuses a typed value that the validator of the record's field refuses, such
  as a score of 9 out of 5, with the message of a value that doesn't fit. Before, the edit raised
  an error.
- On Qt, an `IntInputView` or a `FormIntInputView` emitted `text_changed` each time the user pressed
  Enter in it, also when the text didn't change. The field now emits the signal only when its
  `value` changes, also to `None` as the user empties it. After a step of the arrows, a callback of
  the signal reads the new `value`, not the one from before.
- On Qt, when a callback of `text_edited` replaced the number that the user typed in an
  `IntInputView` or a `FormIntInputView`, such as to limit it, the field showed the callback's
  number while its `value` was the typed one. Both are now the callback's.
- On Qt, an `IntInputView` or a `FormIntInputView` that the user emptied, then left, showed its last
  number again while its `value` was `None`. It now stays empty, as on Textual and the web. At
  Enter, the last number came back too, in the field and in `value`: the field now stays empty. A
  first step of the arrows in an empty field shows its last number, or one in its range, and gives
  it to `value`, which could stay `None`.
- On Qt, on a system in a language that writes "−5" with its own minus sign, such as Swedish, a
  callback of `text_edited` of an `IntInputView` or a `FormIntInputView` read the number from before
  the edit when the user changed a negative number. It now reads the new one.
- On the web, a shortcut follows the letter typed on the user's keyboard. On an AZERTY keyboard, the
  page showed Alt+Shift+A, but the user had to press Q. The shortcuts of Q, Z, W and M were wrong
  too. On macOS, a shortcut still follows the key's position on a QWERTY keyboard, because Option
  changes the letter that the key types.
- On Textual, keys typed while the app is busy act in the order the user typed them. Before, Tab
  then "5" typed during a slow callback wrote the "5" in the field that the user left. A
  paste and a click now wait for the key before them too. A key typed after one that opens a dialog
  goes to the dialog, except for the file pickers, such as Open's.
- A table that a `selection_changed` callback sorts, as a search hides the row selected, shows the
  order's arrow in its header. Before, the rows were sorted without it.
- On Textual, a long table with a filter bar fits its page, its dialog or its pane, and scrolls
  its rows under its headers. Before, alone in the window, it took the height of all its rows, and
  the arrow keys moved the selection out of sight. In a page, an empty space as tall as its rows
  came before the next view.
- On Textual, a page scrolls to the whole detail of a row under a long table alone in the window.
  Before, the end of the detail was out of reach.

## [0.7.0] - 2026-12-27

### Added

- `Job.call_in_process(function, *args)` calls a Python function in another process, so that a long
  computation doesn't slow the app down, and returns its result. Canceling the job stops it at once.
  A generator function reports its progress: `on_progress` gets each value that it yields. An
  exception of the function is raised in the job, with its traceback. See
  [Call a function in another process](https://ehmoussi.github.io/composeui/user-guide/threads.html#call-a-function-in-another-process).
- `DisplayDelay` sets how long a web page waits before it asks for what a task's run changed. Give
  it to a task: `self.build_task(work, display_delay=cui.DisplayDelay(longest=0.1))` shows a chart
  that changes all the time about 9 times per second instead of 3. `longest` is the longest wait,
  `first` the wait before the first request, and `growth` sets how fast the wait gets longer from
  `first` to `longest`. See
  [Show a run sooner on the web](https://ehmoussi.github.io/composeui/user-guide/tasks.html#show-a-run-sooner-on-the-web).
- `SourceTableView.shows_row_numbers` set to `False` hides the position that starts each row, on
  every backend. Use it when the rows have a number of their own. By default, the positions show, as
  before.
- `MeshView.clicked` emits what the user clicks on a mesh, on Qt and the web: a `MeshPick` with the
  number of the cell, that of the nearest point, the shown group and every group of the cell. Enter
  gives the cell at the center of the view. See
  [What the user clicks](https://ehmoussi.github.io/composeui/widgets/meshes.html#what-the-user-clicks).
- A mesh shows a text where the mouse rests, on Qt and the web: the number of the cell, that of the
  nearest point, and the value of the field shown, with all its digits. `MeshView.hover_texts` sets
  its lines, and `hover_texts={}` turns it off. An app translated into a language other than
  French adds these texts to its catalog, or they show in English. See
  [The text at the mouse](https://ehmoussi.github.io/composeui/widgets/meshes.html#the-text-at-the-mouse).
- `Mesh.with_fields(fields)` makes a mesh with other fields that shares the points, cells and groups
  of the first one. Use it in an app that shows a field for each step of a computation, or that
  makes a field when the user asks for it: `Mesh(mesh.points, mesh.cells, mesh.groups, fields)`
  copies the points, cells and groups each time. On a surface of 209,000 points and 208,000 quads,
  each new mesh takes 13 MB less. See
  [One step at a time](https://ehmoussi.github.io/composeui/widgets/meshes.html#one-step-at-a-time).
- `MainView.saved` is emitted once the user saved the study, with Save or Save As. Connect it for
  what the app does after a save. `file_menu.save.triggered` says that the user chose Save, also
  when the study isn't saved, such as when the disk is full. See
  [React to a save](https://ehmoussi.github.io/composeui/user-guide/saving-and-loading-state.html#react-to-a-save).
- `MainView.max_study_size` sets the largest study file that Open takes on the web, 5 MiB by
  default. Before, an app couldn't change this limit. See
  [How the web differs from a window](https://ehmoussi.github.io/composeui/user-guide/web-backend.html#how-the-web-differs-from-a-window).

### Changed

- **Breaking:** `Job.run_process` is now `Job.run_program`, as it runs a program. Its arguments and
  what it returns don't change: rename each call.
- **Breaking:** a `MainView` can't have a field or a method `saved` of its own: the name is now a
  signal. The field raises a `TypeError`, and the signal takes the place of the method. Rename it.
- **Breaking:** A `TreeView` whose `nodes` have more than 400 levels raises a `ValueError`. Before,
  Save failed on a tree of about 500 levels. Open now refuses a study whose tree has more than 400
  levels. Give the view fewer levels, such as only those under the node that the user opens.
- **Breaking:** A process that opened the file of a `shared` database (`location`) can't read or
  write it once another process upgraded it. Each query raises the new `DatabaseVersionError`, a
  `RefusedError`. Before, the previous version of the app went on writing in the new tables. This
  is so after any change of `schema_version`: close the previous version, then start the new one.
  When the app doesn't catch the error, Qt and the web show a notification that asks to restart the
  app. Textual shows it for a job, and ends the app with this message for another callback. A
  process that runs an earlier release of ComposeUI doesn't check the file. See
  [A new version of the app](https://ehmoussi.github.io/composeui/user-guide/sqlite-model.html#a-new-version-of-the-app).
- **Breaking:** The `migrations` of a `shared` database kept in a file run in one transaction,
  without foreign keys. In a migration, `ON DELETE CASCADE` deletes nothing: delete the rows that
  refer to a deleted row too, or the upgrade is refused. `rollback()` and `VACUUM` fail. A study's
  database upgrades as before.
- On the web, a long `TableView` or `RecordTableView` answers sooner to a click on a row, a sort or
  a search. With 10,000 rows, a click took 6 s and now takes 2.3 s. With 2,000 rows, it took 0.6 s
  and now takes 0.5 s. A `SourceTableView` still suits a long table better: it sends only the rows
  around those shown.
- On the web, in Chrome and Edge, a page follows a change faster: the browser no longer computes the
  style of the whole page again at each element that a change adds, removes or replaces. In an app
  of 1,900 elements, a filter that updates four charts and a table takes the browser 90 ms instead
  of 280 ms.
- On the web, in Chrome and Edge, a page with many fields follows a change faster: the browser no
  longer computes the style of each field of the page again. On a page of 990 fields, a click that
  changes a text takes the browser 9 ms to compute the styles instead of 50 ms.
- On the web, a large form follows a change faster: the page's script reads the fields once, not
  once per message, to mark those in error. In a form of 990 fields, this takes 1 ms instead of
  60 ms at each change.
- On the web, a `LogView` that the app puts right after a check box, a check list, a radio group, a
  slider or a path field no longer turns the field red while it shows an error. Use a form row,
  which still does.
- On the web, when the user starts a short job, the page shows its result sooner. It first asks for
  it 0.05 s after the start, then waits longer each time, up to 0.3 s. A job of 0.02 s shows after
  about 0.06 s instead of 0.3 s.
- On the web, the page shows sooner that a job stopped once it is canceled, such as by a Stop
  button. For a program that `Job.run_program` runs, it takes about 0.09 s instead of about 0.2 s,
  and up to 0.4 s, before. On every backend, on Linux and macOS, `Job.run_program` also ends up to
  0.05 s sooner when the program that it stops ends at once.
- On Textual, an app with many views starts faster. Each view that has a key of its own, such as
  Enlarge, reports it as the app starts. The footer now makes its keys again once for a burst of
  reports, not once per report. The widget gallery starts about twice as fast.
- On Qt and the web, a `MeshView` finds the surface of a large mesh faster. On a mesh of 714,000
  tetrahedra, the first display takes a third of the time on the web, and half the time on Qt.
  The gain is largest with NumPy 2.3 or later.
- On the web, a large mesh shows sooner, as its surface compresses faster and to fewer bytes,
  without rounding any value. The gain is largest for a mesh with regular numbering, such as an
  extruded one. A pipe whose surface has 415,000 triangles shows in 0.4 s instead of 0.6 s, and
  its surface takes 0.1 MB compressed instead of 4 MB. On a mesh of tetrahedra that Gmsh made,
  the surface takes 10% fewer bytes.
- **Breaking:** a `MeshField` keeps float32 values in float32, half the memory. Before, it made
  them float64. Code that computes with `MeshField.values` now gets the precision of the values
  given: call `field.values.astype(float)` to compute in float64. The colors and the legend don't
  change. The other numbers still become float64.
- On the web, the server no longer keeps the surface of a `MeshView` once the browser has it,
  except for a field on the cells' corners. With a surface of 415,000 triangles colored by a field
  on its points, a session keeps about 4 MB instead of 18 MB.
- The web server now compresses a large answer, such as the surface of a `MeshView`, without holding
  the other sessions. Before, while it compressed a surface of 400,000 triangles, a click in another
  session waited up to 0.3 s, and up to 3 s when ten pages opened the surface together. On Python
  3.10 and later, Starlette 1.4 does it, which the `web` extra now needs.
- On Qt, a `MeshView` keeps the surface that it draws while only its field or its deformation
  changes. It also keeps it for a new mesh with the same points, cells and groups, such as the
  next step of a computation. On a mesh of 714,000 tetrahedra, such a step takes 0.02 s instead
  of 0.4 s.
- On the web, a `MeshView` is drawn only when it changes, at most once per frame of the screen. It
  was drawn at each frame, about 60 times per second, while the user held a mouse button or a finger
  on it, even without a move. It was also drawn for almost a second after each turn of the wheel.
  This kept the graphics card busy, or the processor of a computer without one.
- On the web, a `MeshView` turns a large mesh faster in a browser without a graphics card, such as
  on a virtual machine: 415,000 triangles turn at about 20 frames per second instead of 7. During a
  drag, slanted lines show steps. They are smooth again once the user releases the mesh, except on
  a HiDPI screen, where the steps stay and are smaller. With a graphics card, the mesh is drawn as
  before.
- On the web, a histogram of a `ChartView` whose bars change height takes the new heights without
  being drawn again, as a line does. A histogram that is stacked, or whose bins end elsewhere, is
  still drawn again.
- On Qt, a `HeatmapView` with many cells moves, zooms and shows the hovered cell without a delay.
  With 240 rows of 240 cells, each takes about 5 ms instead of 300 ms. New values take 40 ms
  instead of 600 ms, and the first display 100 ms instead of 1.7 s. With NumPy installed, the web
  server prepares such a heatmap 3 to 5 times faster.
- On the web, a `GridView` or a `HorizontalView` that holds only form fields shows them in as many
  columns as fit when it is narrower than 42rem. Each column is at least 11rem wide. It stacked
  them in one column, also in a panel of a large screen. With another view, such as a chart or a
  button, it still stacks.
- On the web, a text, number or parsed field of one line sends each key to the app at once: a page
  that follows a value shows it about 10 ms after the last key on a local server, instead of 300
  ms. `text_edited` and `text_changed` now also report texts in between, such as `"2"` before
  `"21"`. They can still skip one: while an answer is on its way, only the last text follows.
  After an answer that takes more than 100 ms, the field waits until the user stops typing for 300
  ms, as before. Text areas, text editors, date fields and path fields still wait for that pause.
- On the web with `--local`, Open takes a study of any size, as uploads do. Before, it took at most
  5 MiB.
- A `ListSource` filters a column of numbers, dates, durations or booleans about twice as fast.
  `Filter.matches` can now take a cell's value without its text: the filter then writes the text
  itself, only when its operator reads it.
- **Breaking:** a `FloatInputView` or a `FormFloatInputView` no longer takes "nan", "inf", a number
  with underscores, such as "1_000", or a number too large, such as "1e999", from the user. Before,
  Textual and the web gave them to the app, and Qt gave the last one. The app's code can still set
  `math.nan` and `math.inf`. An app whose users typed "inf" for no limit takes an empty field, whose
  `value` is `None`, instead.
- **Breaking:** on Qt and Textual, a text, number, date or path field of one line emits
  `editing_finished` once, and only after the user edits it, as on the web and as a text area does.
  Before, most fields that the user only passed over with Tab emitted it too, and so did each Enter:
  a check could mark a required field before the user typed in it. An app that relied on it to show
  "required" calls `form.check()` before it acts, or `run_validator()` at the start. One that ran a
  search again at Enter on the same text gives the user a button. A date or a path picked with the
  field's button no longer emits it as the user leaves the field: connect `value_changed`, or
  `path_picked`.
- **Breaking:** a list or a dict that the app sets in a view's field with
  `on_setattr=attrs.setters.NO_OP` can no longer change in place, like the one that the view starts
  with: after `view.items = [1]`, `view.items.append(2)` raises `TypeError`. Set a new one, for
  example with `view.items += [2]`. Before, only the first `+=` of a list ran the reactive methods
  that read it.
- **Breaking:** on the web, a line of a `ChartView` joins its points in the order of its data, as on
  Qt and Textual. It joined them by increasing x: a circle, a spiral or a hysteresis loop became a
  zigzag. A step line whose x decrease held the wrong values. A line whose x are out of order by
  accident, such as measurements that arrive late, now goes back: sort its points by x. The page
  gets all the points of a line whose x increase and decrease, about 0.8 MB for 20,000.
- On Qt, the context menu of a `ChartView` no longer has pyqtgraph's Downsample entry: it moved the
  points of a line whose x are uneven or not in order.
- `composeui translations` also fails on a translation with a format that can't write what the
  text's can, such as `{value:,1f}` for `{value:.1f}`, or `{value:.1f}` for `{value}`: write the
  format in the text of the code too. It fails on a format that shows other digits, letters or
  parts of a date, such as `{value:.1f}` for `{value:.3f}`. It also checks the
  placeholders in double braces of a text formatted twice, such as `{what}: {{n}}`, and their
  formats. Before, the check passed such a translation.
- **Breaking:** `tr` translates a formatted or joined text, such as
  `self.tr(T("{n} rooms").format(n=3))`, from the text of the code, `"{n} rooms"`. Before, it looked
  for the formatted text, `"3 rooms"`, in the catalog, and the translation check asked for that
  entry. That entry no longer counts: translate the text of the code instead.
- The `tui` extra now needs plotext 5.3.2 or later, and below 5.4. Before, it took any version that
  textual-plotext takes.
- The `dataframe` extra is gone. It installed nothing since 0.4.0, as ComposeUI installs Narwhals
  itself: write `composeui` instead of `composeui[dataframe]`.

### Fixed

- A translation that can't be formatted, such as one with another `{placeholder}` than the text's,
  raised an error, which stopped a change of language halfway. The text now shows as written in the
  code, and the log names the translation.
- A change of language raised `KeyError` once a view showed a translated text formatted twice, such
  as `T("{what}: {{n}}").format(what=name).format(n=3)`. The text now follows the language.
- On the web, a page stopped showing what a job does, until the user's next action, when one of its
  requests failed, such as during a short network cut or on an error of the server. It now asks
  again after 2 s at most.
- After New or Open, a run that `Task.start_latest` had replaced, or the run of a list's row since
  removed, could still write into the new study's database. So could a job that a callback started
  as New, Open or a restore stopped the others. The database now refuses their writes, as it does
  those of the other jobs. Such a job ends too: the `running_changed` and `Task.changed` that tell
  its end now come after `loaded`.
- An app killed while it upgraded the file of a `shared` database, or one whose migration failed,
  left a file that no version of the app could open. Two apps that opened an older file at once both
  ran its migrations, and one failed. The file now upgrades whole or stays as it was, and only one
  of the apps upgrades it.
- Two apps that started at once, without the file of a `shared` database yet, could each make it.
  The file of the second one replaced the first one's, with what its user had written. The second
  one now opens the first one's file.
- On the web, when a callback raised an error, the page didn't show what the callback had changed
  before the error, until the view changed again. The next answer now brings it.
- On the web, a page stopped answering for good, and its job never ended, when a callback used the
  database while the job reported its progress in a transaction. The callback now fails with an
  error that tells what to change, and the job goes on. Save tells the user to try again, and New
  and Open wait for the transaction to end. The callback also fails when two pages wait for the
  `shared` databases of each other's jobs, which froze the pages of the other users too.
- A task refuses an `every` that is infinite or not a number. On the web, the app's pages failed
  while such a task waited for its next run. On Windows, an `every` of more than 49 days stopped
  each repeating task of the app after its current run.
- On the web, the list of a `MultiComboBoxView` stayed open after the focus left it, when a choice
  in it changed a view around it, such as the title of its `ExpanderView`. It now closes when the
  focus leaves it.
- On the web, a hidden form field, such as a `FormInputView`, leaves no empty place in its form, its
  group, its row or its narrow grid. A row kept the width of the field, and a form or a grid its
  gap.
- On the web, the long name of a file that a `FileUploadView` holds goes on several lines. It
  covered the button and widened the page on a phone. In a narrow drop area, the button now goes
  under the texts. It squeezed them.
- On the web, a click or a shortcut, such as Save's, right after typing in a text field could run
  with an older text of the field: a shortcut pressed less than 300 ms after the last key, or a
  click while the server or the network was slow. The text typed now always reaches the app first,
  also when the network lost the field's first request.
- On the web, Save gave no warning for a study that Open then refused, because its file is larger
  than 5 MiB or its data unpacks into more than 100 MiB. New then erased the study without a
  question. Save still downloads such a study, but now warns the user with the size and the limit.
  The study doesn't count as saved, so New, Open and Exit ask first when it has changes.
- On the web, Open did nothing, without a message, when the study file was larger than 6 MiB. It now
  says that the file is too large, and gives the limit.
- On the web, Open did nothing when the user picked the file that they had just opened, such as to
  go back to the study as it was saved. It now opens it again.
- On the web, when Exit in another tab ended the session, Save, Open and Log out could still run on
  a model already closed, and fail. Now they do nothing, nor does an upload, whose error didn't say
  why. The page of Open or of an upload reloads and says that its session ended. Save says that the
  study wasn't saved. Log out goes to the logout address. A page that loads at that moment starts a
  new session.
- On the web, a click or a change of a field that waited while Exit in another tab ended the
  session still ran the app's code, on views and a model already closed. The page now reloads
  instead, and says that its session ended.
- On the web, a click on Log out could leave its page as it was, when another tab asked the server
  for something at that moment: the other tab went to the logout address instead.
- On the web, when a job's callback closed the main view (`MainView.close`), the page stayed until
  the next click. Now it leaves at once, as with Exit, and a page loaded later starts a new session.
- On the web, while Exit or Log out ended a session, the server could answer no other user until
  that session's work, such as a job's callback, was over. Now it goes on answering them.
- On the web, a user could lose the session that they had just started. Exit in one tab ended the
  session while another tab waited for an answer, such as a page's load, or a long upload on
  Python 3.9. That answer then gave the browser the ended session's cookie again. Now a late answer
  leaves the browser's cookie as it is.
- On the web, with Starlette 1.0 or later, a page that stayed open without a reload lost its
  session `browser_ttl` after its load, or `session_ttl` if longer, even while the user worked in
  it. Its requests now renew the session's cookie.
- On the web, after Exit, or Log out in an app that closes too, a click, a change or Save in the
  page could stop it before the next page came. After Log out, the user stayed logged in. After
  Exit, the user read that the session ended and that the last action was lost. Now the page goes
  on to the next one.
- On the web, when the network lost the server's answer to Exit, the page stayed. The user's next
  click then opened the app again, and a message said that the session ended and that the action was
  lost. After Log out in an app that closes too, the user stayed logged in. Now the page leaves by
  itself, within a few seconds of the network's return. After `session_ttl` (a minute at least), or
  a restart of the server, it opens the app again as before.
- On the web, when a session expired, the server could answer no other user until its model was
  closed, and an error of the model's `close` went to another user. The server now closes it apart,
  and logs the error.
- On the web, with a `session_folder`, a server that stopped let the next one start while a job of
  a session ended before the stop, such as by Exit, still ran. The next server then removed the
  files that the user had uploaded for that job. It now waits for the job.
- On the web, quick clicks could act on another row than the one chosen, or be lost. After a click
  on a table's row, a click on a button, then the same on the next row, the button could act on a
  later row. On a slow network, it did even with 0.3 s between the clicks. Of three quick clicks on
  one button, the app got two. Each click on a button, a menu's entry or a check box, and each
  shortcut, now reaches the app, in the user's order. A second click on a button that changes, such
  as Run that becomes Stop, now acts too, as on Qt. So does a click whose button, check box or row
  the app's answer draws again as the user presses the mouse. Enter or a shortcut held down acts
  once. The button that chooses the file of a path field or cell takes no click while the browser
  sends that file.
- On the web, a click right after moving a slider or a range slider could run with an older value,
  when the server or the network was slow. The last value now always reaches the app first. A move
  made while an answer was on its way is no longer lost when that answer changes a view around the
  slider.
- On the web, a text field lost the keys typed while the app's answer was on its way, when that
  answer changed the field's text, such as to capitals, or a view around the field. It now keeps
  them. Such a field emitted `editing_finished` as the answer came, then never again: it now emits
  it when the user presses Enter or leaves the field. A number or a date half typed, such as `-`,
  also stays when a view around its field changes.
- A `FloatInputView` or a `FormFloatInputView` now reads a number in the same way on every backend
  and in every language of the system. A comma counts as a point: "1,5" and "1.5" both give 1.5, and
  the field shows "1.5" once the user presses Enter or leaves it. Before, on Qt on a system in
  French, "1.5" gave 15 and "1,5" gave 1. A comma never separates thousands: "1,500" gives 1.5.
- On Qt, a `FloatInputView` or a `FormFloatInputView` raises no error while the user types a number
  such as "-3" or "1e5". Left on a text that isn't a number, it shows its value again, as on the
  web. Emptied by the user, left on a number typed out of its range, or disabled while the user
  types, it now emits `editing_finished`: a check of the row that runs on this signal didn't run. A
  value that a `text_edited` callback sets stays: the number typed replaced it in the view, not in
  the field.
- On the web, a number field left on a text that isn't a number, such as "4a", now emits
  `editing_finished` when the typing changed its value, here to 4. A check of the row that runs on
  this signal didn't run on the new value. On Qt, a decimal field does the same.
- A decimal number field keeps a text half typed, such as "7e", while the user is in another window.
  On the web, a number or date field had put its value back, and lost the text, as a date field did
  on Textual. The edit now ends, with `editing_finished`, once the user leaves the field.
- On Textual, a date typed while the app was busy disappeared when the user then clicked elsewhere:
  the field showed its last date again, or none, and the app never had the date typed. A
  `ParsedInputView` could lose the last keys: "4gb" became "4 MB". The other fields of one line kept
  their text, but emitted `editing_finished` before the app had the last keys: 1.23 for "1.234". A
  text area or a text editor could emit no `editing_finished`. Each field now gives the app the
  whole text typed, then emits `editing_finished`.
- On Textual, a `TextAreaView` or a `TextEditorView` whose text has mixed line ends, such as those
  of Windows and Linux, reported an edit when the app's code set this text, and gave `text` line
  ends all alike. It now keeps the text that the code set, and reports only what the user types.
- On the web, when the network failed as the user left a text field, the app could miss the end of
  the edit (`editing_finished`), and a number field kept a text that isn't a number. The page now
  sends the end of the edit again with the user's next action.
- On the web, the app ignored a large file when the user made more than 64 edits or clicks while
  the browser sent it. It now takes the file.
- On Qt, the Export of a `HeatmapView`'s context menu writes the cells and their values to an SVG
  file. It wrote the axes only. With PySide 6.11 or later, pyqtgraph 0.14.0 still fails to write an
  SVG file, for every chart: use Save Image instead, with the `report` extra.
- On Textual, a `HeatmapView` with more rows or columns than its room scrolls. It hid the last ones
  without a sign, with the columns' labels. The labels and the titles now stay in view. Only
  the cells in view are drawn: a new grid of 240 rows of 240 cells takes about 40 ms instead of
  390 ms.
- A plain field that an app adds to a view for its own data, such as `count: int = 0`, can change
  once the view is shown: `view.count += 1` runs the reactive methods that read it, without
  `on_setattr=attrs.setters.NO_OP`. Before, it raised `MissingRefreshAttributeFunctionError`: the
  web answered with an HTTP error 500, Textual ended the app, and Qt kept the old value. Such a
  field also takes a NumPy array, which raised `ValueError`. The error stays for a child view
  replaced by another one, and its message now says what to do.
- On the web, the legend of a `ChartView` shows a piece of each line, in its style. Past the eighth
  series, the colors come around again on dashed lines, but the legend showed the color alone: two
  lines looked the same there. The PNG that the page draws without matplotlib shows each line's
  style too.
- On the web, the PNG that the page draws without matplotlib names every series of a `ChartView`.
  Its legend had one row, which cut the names past about ten series. It now takes the rows that it
  needs, and the image is taller for them.
- On the web, the dots of a `ChartView` past the eighth series are triangles, as on Qt, in the plot
  and in the legend. They looked the same as the dots whose color they repeat. The PNG that the
  page draws without matplotlib shows the triangles too.
- On Qt, the legend of a `ChartView` shows the dashes of a line past the eighth series. Its mark
  held one dash, which looked like a line without any. The dashes are now as short as the web's.
- On Textual, a line or the dots of a `ChartView` past the eighth series are drawn in larger dots
  (`•`), in the plot and in the legend. They looked the same as the series whose color they repeat.
- On the web, a `ChartView` shows all the points that have the same x, for dots and for lines. When
  its series did not all have the same x, it kept only the last point of a series at each x. A line
  that goes straight up became a slope. At the end of the x axis, even a series alone lost its
  points after the first, and the y axis did not reach them. Bars of a series at the same x were
  lost too, and all of them when the series was alone.
- On the web, the y axis of a `ChartView` fits the histograms that the legend leaves shown. A hidden
  one still counted: once the user hid the highest one, the bars of the others stayed tiny.
- On the web, the bins of a histogram on a log y axis of a `ChartView` end at their own height. They
  were drawn too high, such as a bin of 100 up to 200 on an axis that starts at 100.
- On a log y axis of a `ChartView`, the lowest bar shows, unless the app or a zoom starts the axis
  at its value. When its value was a power of 10, such as 100, the axis started at that value and
  the bar had no height. On the web, this also happened with other values, such as 300.
- On the web, a `ChartView` with no point to show, a log y axis and a `maximum` no longer freezes
  the page.
- On the web, a `ChartView` shows each bar of a series of more than 4,000 bars. It lost some of
  them, and moved others in a stack.
- On the web, a `ChartView` with a single bar without categories, or a single bin of a histogram,
  shows it at its own width. The x axis was much longer, such as from -0.5 to 100.5 for a bar at 0,
  or about 1,000 days for a bar at a date. The bar looked like a line, or didn't show.
- On Qt and the web, when points of a series have the same x, the hover shows the value of the point
  nearest to the cursor. It always showed the same point. In a stack, it is the bar under the
  cursor. A step line still shows the value that it holds.
- On Qt, when a line of a `ChartView` passes the same x several times, such as a circle, the hover
  shows the value of the part nearest to the cursor. It could show the top of a circle when the
  cursor was at the bottom.
- A `ChartView` shows every dot of a scatter series, at its own place. On Qt, a zoom hid the dots of
  a series whose x were not in order, even a short one. A long series lost most of its dots, and
  showed others at places where the data has none. On the web, a series of more than 4,000 dots lost
  a third of them or more, and a zoom did not bring them back. A page with very many dots is larger
  now: about 0.8 MB for 20,000.
- On Qt, a long line of a `ChartView` keeps its shape when its x are uneven or not in order, such as
  a solver's adaptive steps or a closed curve. Its points moved by up to tens of pixels, its end was
  missing, and a spiral became a zigzag. A zoom into a closed curve hid parts of it.
- On the web, a long line of a `ChartView` with uneven x, such as a solver's adaptive steps, keeps
  the points that are far apart. It kept only a few of them, and cut across the others.
- On Qt, a scatter series of a `ChartView` without points has its own color in the legend. Its mark
  was blue gray, whatever the series.
- On the web, a point of a line without an x (NaN) leaves a gap, as on Qt. The line crossed it.
- On Qt and in report images, the area of a filled line that goes back, such as a closed curve, is
  painted down to 0 under all of it. Parts of it were missing.
- On Qt and Textual, the area of a filled line of a `ChartView` on a log y axis goes down to the
  bottom of the plot, as on the web. It stopped at 1: under a line whose values are less than 1, it
  was painted above the line. On Qt, the axis also went as far as 1, however far the values were.
- On the web, a line of a `ChartView` in steps (`step=True`) holds its value up to a gap, as on Qt
  and Textual. It stopped at the last point before the gap. In report images, its area stopped there
  too. A zoom in on such a value, without its point, showed an empty chart.
- On Qt, Textual and in report images, a line of a `ChartView` in steps drew the y of a point
  without an x (NaN) as a rise at the next point, and Qt showed it at the cursor. The point now
  leaves a gap, as on the web.
- On the web, a dashed or dotted line of a `ChartView` moves smoothly when the user zooms in far
  between two points. Each drawing took up to 0.2 s, and past some zoom the line became solid.
  Zoomed ten million times, a line and its area could miss a part of the plot.
- On Textual, a filled line of a `ChartView` with gaps had a dot in each gap, at the level that its
  area goes down to. A gap is now empty.
- On Textual, a filled line of a `ChartView` that is noisy, or that turns back many times, no longer
  stops the app for a second or more at each drawing. Its area takes about as long to draw as the
  line itself.
- A line of a `ChartView` did not show a point without a point next to it, such as the only
  computation done among failed ones, or the only point of a line. Qt, the web and report images now
  show it as a dot, as Textual did.
- On Qt with pyqtgraph 0.13, a filled line of a `ChartView` with gaps painted one band from its
  first point to its last, over the gaps. Each part of the line now has its own area, as on the web.
- A long line of a `ChartView` with many small gaps, such as a missing value every 10 points, lost
  most of its points. On Qt, with 200,000 points, nothing was left of it. On the web, with 20,000
  points, only a few marks were left. Both now draw the whole line, and a gap takes its own room
  only. A gap narrower than a pixel does not show. On the web, a wide gap starts and ends at its
  place in the data, also close to a small gap.
- On the web, a `SourceTableView` stays where the user scrolled it when its data changes, such as
  each new result of a study. It went back to the first row at each change. The keyboard's focus
  stays too, on the header or on the row at the same position. A sort, a search, a filter or a new
  `source` still starts from the first row.
- On the web, when the app changed a `MeshView` during the user's drag and the user released the
  mesh elsewhere on the page, the app got the new camera only once the pointer came back over the
  mesh. It now gets it at the release.
- On the web, a `MeshView` that the app disabled while the user turned or zoomed the mesh kept the
  user's camera, which the app didn't have. It now shows the app's camera, and the turn stops.
- On Qt, a `MeshView` that the app disabled or hid while the user turned the mesh kept turning with
  the mouse once it was back, without a button held, and the mesh no longer fitted the view. The
  turn now stops, and the view shows the app's camera.
- On Qt and the web, a click on a `MeshView` that didn't move the mouse set `camera` to the camera
  shown and emitted `camera_changed`. The view then no longer fitted the mesh when its size
  changed. Such a click now leaves the camera as it is, also when the hand moves the mouse by less
  than 3 pixels.
- On the web, a `MeshView` whose size changed while the user turned the mesh, such as when a panel
  opened beside it, showed no mesh for one frame. It now shows the mesh at its new size
  at once.
- On the web, Save Image of a `MeshView` always saves the image on a light background, as the mesh
  was at the click. It could save the page's colors, such as a dark background, when the view
  changed just after the click while the user held the mesh, or just after a turn of the wheel.
- On the web, a `MeshView` shows again after the browser took its graphics back, such as while the
  computer slept. It stayed empty until the user loaded the page again.
- On the web, an answer of the server that arrives late no longer shows older content over newer
  content, such as the previous rows of a table, nor the lines of a console in another order. The
  page no longer drops the answer to a request that took long to arrive, such as a large file's,
  when a later request was answered first. When an answer comes more than 5 s after a later one, the
  page shows the views that it changed as they now are. A `SourceTableView` scrolled again before
  its rows came no longer stays blank.
- On the web, when the network lost the server's answer to a click, or a proxy answered it with an
  error, the page kept showing the old value until the view changed again or the user loaded the
  page again. The page now asks the server for what it missed, within a few seconds of the network's
  return, without loading again. A text being typed stays.
- On the web, when the network lost a click on a button of a dialog, the dialog closed on the page
  but stayed open for the app. The button that opens the dialog then did nothing until the user
  loaded the page again. A check box, a drop-down list, or a tab went on showing a change that the
  app never got. Now, once the network is back, the dialog opens again, and these views show what
  the app has. Meanwhile, once the request fails or a proxy answers it with an error, the page says
  that the server doesn't answer. If an action never reached the app, the page then says so. The
  page doesn't send the click again by itself: the user does it again, or not. A text typed in the
  dialog's form stays.
- On the web, a `MeshView` keeps its last image until the next one is whole, when its field, its
  deformation or its mesh changes, such as at each step of a computation. It showed the mesh in its
  plain color, and undeformed, for a moment at each change: a quick move through the steps
  flickered. The title and the legend now change with the image. When the steps go faster than the
  server's answers, the browser no longer logs 404 errors.
- On the web, a click on a row of a `SourceTableView` selects the row that the page shows. While a
  sort, a filter or new data was on its way, the click selected the row that took its place. When
  the row clicked is no longer in the table, or when the server can't tell which row it was, the
  click selects nothing, and a table that selects one row clears its selection.
- On the web, the server no longer answers with an HTTP error 500 to a crafted request whose number
  is malformed, such as "²" or thousands of digits: a row, a column or a position of a table, a
  notification to close, a crumb of a `BreadcrumbView`, or one of several `server_roots`. The same
  goes for the lengths of a splitter's panes that are too large. The server ignores such a request
  or refuses it. ComposeUI's own page never sends one.
- Open refuses a study file that holds an integer too large for a decimal number (`float`), such as
  one of 400 digits, on every backend. Before, the error left Open's callback, and the web answered
  with an HTTP error 500.
- Open refuses a study file whose JSON has more than 900 lists and objects inside one another, as a
  file that isn't valid, on every backend. A web app refuses such JSON in a crafted request too.
  Before, the error left Open's callback, and the web answered with an HTTP error 500. On Python
  3.12 and 3.13, in a thread with a small stack, as in the Alpine images of Python, the whole app
  could stop.
- On Qt, a `SourceTableView` keeps the current row at its position when its rows change, or goes to
  the last row when fewer are left. It forgot it at each change, so the arrow keys started again
  from the first row.

## [0.6.0] - 2026-12-23

### Added

- `RadioGroupView` and `CheckListView`, and their form rows, lay out their choices side by side
  or one above the other, as their `orientation` says (`Orientation.HORIZONTAL` or
  `Orientation.VERTICAL`). Side by side, the choices wrap onto the next line when the row is
  full. `RadioGroupMixin` and `CheckListMixin` hold the field.
- A router lists its pages in the sidebar, grouped in sections, with
  `navigation = PageNavigation.SIDE_LIST` and each page's `page_section`, on every backend. The
  main view needs a `SidebarView`. A page's `badge`, such as a count, shows after its title, in a
  toolbar or a side list. A study doesn't save the badge: New and Open leave it as it is, and a
  reload and an idle web session keep it.
- `TextEditorView.can_enlarge` lets the user enlarge a text editor to the whole window, to read or
  edit a long file, then put it back. In the text, the first Escape keeps its role, and a second
  Escape puts the editor back.
- `max_height` on `TableView`, `RecordTableView` and `SourceTableView` sets the most height of a
  table, in pixels, on every backend. The table scrolls its other rows, and its headers stay at the
  top. An enlarged table takes the whole window. On the web, a table of records keeps its scroll
  when the user clicks a row.
- `TreeView.max_height` sets the most height of a tree's nodes, in pixels, on every backend. The
  tree scrolls its other nodes, under its search field if it has one. On the web, the tree keeps its
  scroll when the user selects or expands a node.
- `MarkdownView.max_height` sets the most height of a Markdown text, in pixels, on every backend.
  The view scrolls the rest of its text, with the mouse, or with the keys once it has the focus.
- `MetricView.better` says which way a metric's figure is better, on every backend.
  `Better.HIGHER`, the default, shows a rise green. `Better.LOWER` shows it red, such as for
  failed tasks. `Better.NEITHER` keeps the badge gray.
- `TextEditorView.height` sets the height of a text editor's text, in pixels, on every backend,
  as `ConsoleView.height` does for a console. An editor that fills the window or is enlarged
  takes the room it gets.
- New, Open and Exit can ask before they stop a long calculation: build its task with
  `asks_before_close=True`, on `Jobs.task` or `View.build_task`. The main view's `stop_run` dialog
  asks "A calculation is running. Stop it?", also when the user closes a Qt or Textual app without a
  File menu. When the study has unsaved changes too, one question asks about both.
- `Application` starts the app's services in a `with` block, for a test, which has no `run`:
  `with Application(..., services=[...]) as app:`. `running_services(...)`, from
  `composeui.core.services`, starts services for the jobs of a main view that no app built, such
  as `MainView()`. When a job waits for a service that no block started, the `TimeoutError` of
  `jobs.wait()` names the service. At its end, each block raises one `ServiceError` that names each
  service whose setup still fails, or whose function failed after its `yield`.
  Once a block ends, the threads of the services' jobs are over, unless the log warns that they
  still run.
- `MapMarker` is a map's point with a `value`, a `radius` in pixels, and a `text`, on Qt and the
  web. `MapView.color_scale` gives each value its color, and a legend under the map shows the
  scale, with `legend_title` and `value_format`. When no point has a value, the points are blue,
  and the map shows no legend. When other points have a value, a point without one is gray. The
  text shows while the pointer is over the point, as plain text.
  `points_of(..., value=..., radius=..., text=...)` reads them from a dataframe's columns.
- The world earthquakes example filters a year of USGS events by magnitude, period, depth, and
  type, and shows metrics, a map colored by depth and sized by magnitude, with each event's place
  on hover, a histogram, a bar chart of the depth classes, a daily chart, and a table exported as
  CSV. It includes a Parquet sample, so that it needs no download, and runs with uv as a
  standalone script.
- The earthquake sequences example grows the earthquakes dashboard into an application. It
  reviews the aftershock sequences of the USGS catalogue since 1970, a million events: pages
  grouped in sections of a side list, a tree of the regions and their sequences beside a table of
  the sequences, annotations checked in a form dialog, deletions confirmed, a report, a SQLite
  study, and a French translation.
- The earthquake analysis example gives an app to a notebook's analysis, a module that imports
  nothing from ComposeUI. It fits the Gutenberg-Richter law to the USGS catalogue, by region and
  period. A task calls its functions, and the app shows a Matplotlib figure as an image. A click
  on a chart chooses the magnitude from which the catalogue is complete, and the user downloads a
  Markdown report with the figures.
- The Vélib' example follows the bike-sharing stations of Paris live, on every backend (without
  the map on Textual). A service reads the feed every minute for every session. The app shows the
  bikes available, the empty and full stations with their trend, a map, alarms that the user
  acknowledges, and a history that the app keeps in memory.
- The heat sink study example sizes the heat sink of an electronic component: a sweep of one input,
  a grid of two, or a Monte-Carlo draw of the uncertain ones. A drawing shows the section as the
  user changes the form. A job computes the points with a thermal model in NumPy. Stop keeps the
  points computed, and Continue computes the others, also in a saved study opened again. The app
  shows curves, a heatmap, a histogram, and the probability of exceeding 90 °C, and downloads a
  report with its figure.
- The heat sink results example shows the temperature of a heat sink in 3D, on Qt and the web, from
  two results or a user's own VTU file. The user colors the part by its groups or by a field, such
  as its von Mises stress on the corners of each cell. The user shows one fin among the others with
  the curve of its temperature, magnifies the deformation, and picks a preset view. Two heat sinks
  show side by side, with the same colors, and each follows the other's camera.
- The heat sink solver example runs an existing program from a terminal, Qt or the web, and follows
  it. The app writes the input file from a form, draws the residuals on a log scale as they come,
  shows the output in a console, and stops the program. The heat sink results example opens its
  result.
- The widget gallery example shows every public view, a page per family, each view above the
  code that makes it, on Qt, Textual, and the web. Textual has no map and no 3D view.
- `@shared_data` shares a tuple, a named tuple or a frozen `attrs` class of frames, arrays and
  immutable values, such as a catalogue of two Polars frames. Each session gets its own copy of
  the container, with each item shared by its own rule: a frame is a clone, an array a
  read-only view.
- After `loaded`, Open shows a warning in the notification bar when it left out values that the
  app no longer takes, with their count. Such a value is a choice no longer offered, a sort or a
  filter on a column that a table no longer takes, or a table's selection. Before, the log alone
  told of a choice, and nothing told of a sort or a filter. The warning stays until the user
  closes it, or until the next New or Open. A reload, a web session that wakes, and a restore of
  the unsaved work warn in the same way when the study has a file.
- On Qt and Textual, Save asks before it replaces a study file that values were left out of,
  such as a choice that the app no longer offers: the file would lose them. After New, Open, or
  a Save into that file, Save no longer asks, and a Save into that file clears the warning of the
  values left out. A reload and a restore of the unsaved work keep the question.
- `import composeui as cui` gives the API that apps use in one name: `cui.FormView`,
  `cui.run`, `@cui.define_view`. `composeui` holds the public names of the modules of
  `composeui.core` that apps use, which keep them too, and type checkers see each with its type.
  The user guide uses this form. An app that uses Ruff's `TC` rules adds `composeui.define_view`
  and `composeui.define_csv_row` to `runtime-evaluated-decorators`. An app now loads these
  modules at its start, about 20 ms more, the SQLite model included. Narwhals and
  `urllib.request` now load only when the app uses them. Before, the dashboard helpers and
  `DataFrameSource` loaded Narwhals, and the SQLite model loaded `urllib.request`, as soon as
  their module was imported.

### Changed

- **Breaking:** the web server answers 400 to a request whose address names another host than
  `localhost`, an IP address, or a name of the new `WebSettings.allowed_hosts`. Another site
  could otherwise point its own name at the server's address, and reach the app from the user's
  browser (DNS rebinding). An app that users open at a name, such as `http://mypc:8000` on a
  network or `app.example.org` behind a reverse proxy, now gets 400 until it allows that name:
  `WebSettings(allowed_hosts=("app.example.org",))`, or the environment variable
  `COMPOSEUI_ALLOWED_HOSTS=app.example.org`, whose names add to those of the settings. A name
  given to `--host` is allowed too. A test that drives the app with Starlette's `TestClient`
  gives it an address of the computer, such as `base_url="http://127.0.0.1"`: the server
  refuses the client's own name, `testserver`.
- **Breaking:** the web backend's new `--local` option says that the server serves its user
  alone, on a computer that only they use. It sets
  `WebSettings(client=ClientCapabilities.local())`. Such a server takes uploads of any size, as Qt
  and Textual do: `max_upload_size` no longer applies to it. Open still takes a study of at most
  5 MiB. The server refuses to start with a `--host` that other computers reach, such as
  `0.0.0.0`. The app refuses a `user_header`, and host names in `allowed_hosts` or
  `COMPOSEUI_ALLOWED_HOSTS`. An app that sets a local client and needs a limit sets
  `multi_user=True`:
  `ClientCapabilities(shares_files=True, can_open_on_desktop=True, multi_user=True)`. An app that
  sets a local client with `--host 0.0.0.0`, a `user_header` or host names no longer starts: serve
  it as `ClientCapabilities.served()`. An app that declares its own `--local` option gets an
  argparse conflict on the web: remove the app's option, and read `main_view.client` instead. Qt
  and Textual refuse `--local`. Never use `--local` behind a reverse proxy, an SSH tunnel or a
  forwarded port, which the server can't always detect.
- **Breaking:** each field has one form row, `Form...View`, such as `FormInputView` or
  `FormComboBoxView[str]`, in place of its `Row...View` and `LabelRow...View`, which are gone with
  `FormLabelRowView`. A row's `label` is `None` by default, for no label, a text, or a
  `FormLabel` with its `help` and `help_button_text`, which are no longer fields of the row: a
  row's help needs a label. Code can change `label` at any time. A former `LabelRow...View`
  without a label now has none: Qt lays its field across the form, and Textual and the web
  leave out the empty line of its label. Give it `label=""` to keep the label's place. Move
  each row's `help="..."` into its label: `label=FormLabel("Name", help="...")`. This command
  renames the classes, and only those of ComposeUI:

  ```bash
  sed -i -E 's/\b(LabelRow|Row)((Input|TextArea|FloatInput|IntInput|ParsedInput|DateInput|FileUpload|FilePathInput|SavePathInput|FolderPathInput|Slider|FloatSlider|RangeSlider|FloatRangeSlider|DateRangeInput|CheckBox|RadioGroup|ComboBox|CheckList|MultiComboBox)View)\b/Form\2/g' $(git ls-files '*.py')
  ```

- **Breaking:** a view of your own that a radio group's renderer shows
  (`_renderer_key = "radio_group"`, or `_field_renderer_key` for a form row) builds on
  `RadioGroupMixin` instead of `ValuesGroupMixin`, and one that a check list's renderer shows
  builds on `CheckListMixin` instead of `MultiValuesMixin`. The renderers read `orientation`,
  which only the new mixins have: such a view on the old mixins fails when it is rendered.
- On Textual, a radio group puts its buttons side by side by default, as Qt and the web do. Set
  `orientation=Orientation.VERTICAL` to keep them one above the other.
- On Qt, a map fills each point on its own, in the order of the list, as the web does. A map of
  thousands of points draws several times faster, and points that overlap get darker where
  they are dense.
- **Breaking:** `PageView.action` is now a `PageAction`, the `ActionView` that holds the page's
  section and badge. A page whose `action` is an `ActionView` raises `AttributeError` when its
  badge is read, as when the page is drawn, and its section too once code sets `action`: give it
  a `PageAction`. A page can't name a field `title`, `icon`, `section` or `badge`, the
  properties that its entry shows: it raises `TypeError` rather than lose the field's view.
  Rename such a field.
- **Breaking:** each app runs its own services, where the process ran one for every app. A job
  asks the services of the app that built its main view. A job of a main view that the app didn't
  build, such as a `MainView()` made in a callback, gets a `ServiceError`: start the job from the
  app's main view. On the web and in a test, a call made before the app runs waits for its start,
  where it raised a `ServiceError`.
- **Breaking:** `@shared_data` refuses a frozen `attrs` instance that holds an attribute outside
  its fields when the load ends, such as a cached property read during the load. It refuses a
  frozen `attrs` class with a `__new__` of its own, an exception class included. In a `frozenset`,
  or an array or a column of Python objects, it refuses a frozen `attrs` class without slots or
  with a cached property. It refuses a subclass of `tuple` or `frozenset` whose instances can hold
  attributes, and a subclass of `tuple` other than a named tuple that holds a value to copy. It
  refuses a NumPy structured array whose field of Python objects holds a value that a session
  could change, such as a list, as it refuses an array of such objects. It refuses a NumPy void
  scalar, such as a structured one, whose fields a session could write. A session could change
  these values for all the others. Read a cached property in the session's job, not in the load,
  and give these `attrs` classes and subclasses `__slots__`. In a structured array, hold tuples
  rather than lists. In place of a void scalar, return its fields as a tuple, `value.item()`. A
  frozen `attrs` class without slots, or with a cached property, is now copied for each session.
- **Breaking:** when a run of `Task.start_latest` or of a repeating task fails, the task clears
  `result` and `has_result`. To keep a result to show after a failure, an app copies it in a
  `finished` callback. Before, the task kept the result of the run before. `Task.show_state` then
  showed the old data and no error, and data that an app hid after a failure came back during the
  next run. When such a run is canceled and raises `JobCanceledError`, the task still keeps the
  result of the run before.
- **Breaking:** a study no longer saves the app's setup, which the app's code sets. For a button:
  the `variant` of a button, a download button, a menu button, or a dialog button, and whether a
  dialog's button closes or checks. For the window: its minimum size, the status bar's
  `timeout`, and an action's `shortcut`, `is_checkable` and `data`. For the other views: the
  `is_filled` of a slider, the `has_reload` of a file path input, the `decimals` of a
  `FloatInputView`, a link's `route` and `query`, and a metric's `delta_format`. A study saved
  before opens with the app's own values, and New keeps them. A reload and an idle web session
  take them from the app's code too, so a change of the code shows at the next reload. An app
  that sets one of them from the study's data, such as a link's `query`, sets it again in a
  callback of `loaded`: Open keeps the previous value, and a reload gives the code's.
- A study no longer saves whether an expander is open: it is layout, as the sizes of the panes
  are. New and Open leave it as it is, and a reload and an idle web session keep it.
- **Breaking:** a study no longer saves a progress bar's `value` and `maximum`, the `badge` of a
  tab, or a notification bar other than the main view's: Open keeps them, and New sets them
  back. An app that shows a study's data in one of them, such as a count of saved runs in a
  badge, sets it again in a callback of `loaded`. A reload and an idle web session keep the
  progress bars and the badges, and set them before `loaded`, whose callbacks show them anew.
  They don't keep a notification, which would come back without the timer that removes it.
- `histogram` counts a NumPy array, or a pandas or Polars series, with NumPy when it is
  installed, else with the series' library. A million samples take about 30 ms, where they took
  250 ms one at a time in Python.
- On Qt, a `ChartView` with many series updates faster when only their values change: 240 lines
  take 0.3 s, not 1 s.
- The data explorer example now profiles a CSV or Parquet file that the user drops or chooses, or
  the USGS earthquake catalogue: a summary of each column, the histogram of a column, a heatmap of
  the correlations, and the rows in a table colored by a scale, filtered and exported as CSV.
  Polars reads the files, or pandas with `--engine pandas`, and it runs with uv as a standalone
  script.
- The examples that the new ones replace are removed. The heat sink results example replaces
  `beam.py`: a mesh's groups, its fields, a field on the cells' corners, its deformation and its
  camera. The world earthquakes and earthquake sequences examples replace `kelmarsh.py` and
  `kelmarsh_study.py`. The world earthquakes example also replaces `uberdashboard.py` and
  `uberpickupsframe.py`, and "A first dashboard" of the user guide now builds a smaller version of
  it. The heat sink study replaces `pipesweep.py`, also in the screenshots of the README. The
  Vélib' example replaces `webhello.py`: it builds a `WebApplication` without `run`. The heat sink
  solver replaces `textual_demo.py`: it starts on Textual. The earthquake analysis replaces
  `figureviewer.py`: a slider redraws its Matplotlib figure. For an image from a file, see the
  widget gallery. The heat sink solver replaces `markdownviewer.py`: an option of the app's own,
  and a notification that says why a file can't be read. The earthquake analysis shows its report
  in Markdown. The earthquake analysis replaces `batman.py`: a click on its chart picks a
  magnitude. For series in their own colors and fills, see the widget gallery. The heat sink
  solver replaces `studyinputs.py`: a table of a case's files, with a path widget for each row's
  kind. For a file path input with a reload button, and a field that asks before it replaces a
  file, see the widget gallery. The heat sink study and the Vélib' example replace `taskview.py`:
  a task with its progress and a Stop button, metrics with their change, and a button in each row.
  "Running work in threads" of the user guide starts two jobs side by side, and says how to cancel
  all the jobs. The earthquake sequences example and `uberpickups.py` replace `largetable.py`: a
  table of a million rows, sorted and filtered as the user asks, and a SQLite database of a
  million rows that every session shares. The earthquake sequences example and the heat sink study
  replace `pipeform.py`: pages, a confirm dialog, a French translation, and a form with checks of
  several rows. The earthquake sequences example is the example of "Translating the app" now. For
  a menu and a group form, see the widget gallery. The heat sink study replaces `pipechart.py`:
  curves with a limit, a chart tab beside a table tab, and check boxes and comboboxes in cells.
  For lines in steps and a header in groups, see the widget gallery.
- The Uber pickups example runs from a copy of its script, with `uv run uberpickups.py`, as the new
  examples do. It saves its studies as `.uber` files: Open no longer offers a study saved as
  `.streamlit`. Rename such a study to `.uber`.
- The pipe catalogue example runs from a copy of its script, with `uv run pipecatalogue.py`, as
  the new examples do.
- **Breaking:** when a callback of `loaded`, or the model's `loaded`, raises `InvalidStateError`,
  `open_study` raises a `RuntimeError` with this error as its cause: the study is open. Before, it
  raised the `InvalidStateError` itself, which says that the file doesn't fit the app and that
  nothing changed. Where code around `open_study` catches the callback's `InvalidStateError`,
  catch `RuntimeError` and read its `__cause__`.
- From Python 3.10, ComposeUI needs Narwhals 2.28 or later, which reads a dataframe while another
  thread imports NumPy, pandas, or Polars. On Python 3.9, it still needs 2.21 or later.
- **Breaking:** `DataFrameSource.ordered_ids` gives positions, and the ids of an integer
  `id_column` without nulls, in an `array` of 64-bit integers, as `SqliteSource.ordered_ids`
  does, and other ids in a list. With NumPy installed, a new frame of a million rows shows in a
  `SourceTableView` in about 5 ms, where it took 130 ms. Code that compares the ids with a list,
  such as `ids == [0, 1]`, compares `list(ids)`.

### Fixed

- On Qt, the button that retracts a sidebar without a title stays on the right of its header,
  rather than in its middle.
- On Qt, radio buttons wrap onto the next line when their row is full, as on the web. Before,
  they made their row wider than the window.
- On the web, the first Escape in a text editor in a dialog no longer closes the dialog: as
  outside a dialog, it lets Tab move the focus out of the text, and the next Escape closes the
  dialog.
- On the web, Escape puts a view enlarged in a dialog back in its place, and the dialog stays
  open. An Escape in a field of the view stays the field's, and doesn't close the dialog either.
  Before, Escape closed the dialog.
- On the web, a field in a frame with an icon or a unit, such as a table's search or a number
  field with a unit, shows the focus outline only around its frame. Before, the field also had
  its own outline, which drew two lines inside the frame.
- On the web, the focus stays in an enlarged view. Before, Tab could reach the controls hidden
  under it, and the keys went to them.
- On the web, a view enlarged, then drawn again while a dialog is open over it, goes back to its
  place under the dialog. Before, it covered the dialog, which the user could no longer reach.
- On Qt, an enlarged view goes back to its place once it, or a view around it, is disabled, for
  example by a job. Before, it stayed enlarged, and its disabled button and Escape could not put
  it back until it was enabled again.
- On Qt, a chart fits a series much narrower along x than the one before, such as x from 1 to 3
  after x from 1 to 172,800. Before, the chart kept the old x and drew no point of the series. A
  chart also fits a series alone on the second y axis, whatever its x. Before, the chart showed
  only a part of it.
- On the web, the axes of a chart and of a heatmap write their numbers in full, rather than rounded
  to 3 decimals. Before, a log axis showed 0 for 1e-8, and a linear axis could show the same number
  at several ticks. An axis writes a number nearer to 0 than 0.001, or from 1e12, with a power of
  10, such as `1e-8`. A linear axis does so for all its numbers or none. The left and right axes
  of a chart widen for long numbers, such as 100,000,000,000. Before, the chart cut them. On a
  phone, these numbers get powers of 10 too, to leave the plot its room.
  On Qt and Textual, the axes of a chart follow the same rules, and put their ticks at round
  numbers. Before, on Qt, a log axis over a narrow range, such as 1.2 to 1.25, had no numbers, and
  a log axis wrote 1e-8 as 10⁻⁸. Textual split each axis in even parts, such as 0.83, and wrote
  1e-8 as 0.0000000.
- When a study file lacks a field, such as one added to the app after the file was saved, Open
  sets the field to its value in a new study. Before, the field kept the value of the study open
  before, so that one study showed values of another.
- A run of a task that has `Task.disables` or `Task.cancel_with` is no longer an unsaved change of
  the study, nor is a file that a `DownloadView` makes in a job. A study saved during a run holds
  whether the task's views are enabled as it was before the run. Before, New, Open and Exit asked
  during a run about changes that the user didn't make, and a study saved during a run had an
  unsaved change once the run was over.
- `Task.show_state` makes no unsaved change when it shows or hides its views. A result that the
  study holds, such as a chart's series, is still one. After New, the views stay hidden until the
  task has a result. Before, the study could have an unsaved change right after New.
- Open leaves out a table's selected rows that the table no longer has or selects, rather than
  refuse the whole study.
- A callback of `loaded`, or the model's `loaded`, that raises leaves the study open, as before,
  and the rest of New and Open happens all the same. Before, the study counted as changed, and a
  restore of the unsaved work stopped the autosave. The web kept the name of its own copy of an
  uploaded study, which Save then downloaded as `study`. A reload and a web session that wakes now
  log the error, also one of `session_restored`, and go on. Before, a web session that woke lost
  its unsaved work.
- On the web, an uploaded study whose callback of `loaded` starts a new study, or opens another
  one, keeps that study's name, as on Qt and Textual. Before, it took the uploaded file's name.
- A field that a subclass declares again, such as a table's `row_menu` given a menu of the
  subclass, keeps the checks, hooks, tags, and place of the base's field. Before, the new
  declaration dropped them: the menu took a file action, could be replaced once the table was
  built, and a study saved it. The field also went after the others: a page showed the view
  last, and Open refused a study of a table that redeclares `selection_mode` with several
  rows selected.
- `@shared_data` refuses a tuple or a frozen `attrs` class that holds itself through its items.
  Before, the check never ended. A refused value leaves the app's NumPy arrays as they were before
  the load.
- A `@shared_data` load no longer fails with "partially initialized module" while another
  thread imports NumPy, Polars, PyArrow or pandas. Two jobs that start together could make it
  fail.
- When an app stops a service, the service waits for the threads of its jobs, then runs the end
  of its function. Before, a canceled job that did not look whether it was canceled, such as in
  a long command, went on after the function closed what the job used. The stop keeps its limit,
  and logs a service whose jobs still run.
- `histogram` counts a NumPy array by its samples' exact values. Before, NumPy 2 compared a
  float32 or float16 sample with an edge in float32 or float16, and a large integer or float with
  an edge in float64: a sample just below an edge, such as 0.7 in float32, could fall in the next
  bin. An integer edge past the range of floats no longer raises `OverflowError`.
- `DataFrameSource`, `points_of`, `series_of`, `fill_from_frame`, and the dashboard helpers read
  a dataframe while a job imports NumPy, pandas, or Polars for the first time. Before, they could
  fail with "partially initialized module". On Python 3.9, only NumPy is covered: import pandas
  and Polars when the app starts, not first in a job.

## [0.5.0] - 2026-12-17

### Added

- `Fill(minimum_height=600)`, as a field's `FILL` metadata, sets the least height of a view that
  fills its column, such as a log that needs more lines than the 16rem of the web. In a shorter
  window, the view keeps it and the page scrolls.

- `MainView.time_zone` is the time zone to show the user times in, on every backend:
  `when.astimezone(main_view.time_zone)`. On the web, it is the browser's, so that each user reads
  their own hours, not the server's. The first page that a browser opens loads twice, to ask for
  it. On Qt and Textual, it is None, the computer's own time zone. The `web` extra now installs
  `tzdata`.

- `ColorLegendView.value_format` and `MeshView.value_format` set how a legend writes its values,
  such as `"{:.3g}"` for 3 significant digits. The image that a `MeshView` saves follows it.

- `@service`, in `composeui.core.services`, runs work of the whole app on a thread of its own, from
  the app's start to its stop, once for every session: one connection, one poller, or computations
  that go on after their browser is closed. Pass it to `run(..., services=[...])`. A session's job
  uses it with `relay`, which follows a job of the service, and `call`.

- `StatusZones` keeps views shown at the right of the status bar's message, on Qt, Textual and the
  web: its fields are a `LabelView` for the state of the app or the date of the last run, and a
  `ProgressBarView` for a computation. It is a field of the main view. The zones are not part of a
  study.

- `Ribbon` shows the window's commands as tabs (`RibbonTab`) of titled groups (`RibbonGroup`) of
  actions. Qt shows a ribbon of large buttons, the text under the icon. The web shows each tab as
  a menu of the page header. Textual shows it as a button that lists the tab's actions: F10
  opens the first tab's list, and Left and Right the list of the tab beside it. A shortcut works
  whatever tab shows.

- `FloatInputView.unit` and `IntInputView.unit`, and those of their row views, show a unit in
  the field, at its right, such as "MHz", on Qt, Textual and the web. The unit is never part of
  `value` or of the text that the field reports, and a study does not save it.

- On Qt and the web, a `ChartView` and a `HeatmapView` have a toolbar: Zoom, Pan, Reset View and
  Save Image. On Qt, a drag can then zoom into a rectangle. On the web, a drag can then move what
  the chart shows. `drag_mode` (`DragMode.ZOOM` or `DragMode.PAN`) holds what a drag does. A
  `PieChartView` has Save Image alone. `show_toolbar=False` hides the toolbar. On Qt, it adds 29
  pixels to the `height` of the view.

- `ChartView.region` and `HeatmapView.region` hold the part shown, a `ChartRegion` of an `x` and a
  `y` range. The app reads where the user zoomed, sets a region to zoom, and `None` to show all the
  data. `region_changed` tells each zoom or move of the user's, on Qt and the web. Textual shows
  the region of a `ChartView`. A page reloaded on the web keeps the region.

- `ButtonView.icon` shows an image file before a button's text, and `icon_only` shows the icon
  alone, such as a plus that adds a row, with the text as its tooltip and its name to a screen
  reader. On Qt and the web, an SVG icon takes the color of the button's text. Textual shows the
  text. `DownloadView` and `DialogButtonView` take them too.

- `ChartView.hidden_series` lists the series that a chart does not draw, on Qt, Textual and the
  web, and `series_toggled` emits the one that the user hid or showed from the legend, on Qt and
  the web. They name a series by its `key`, its name unless given
  (`Series.line(..., key=...)`), so a series stays hidden in a new `series` list. The study saves
  them, and a report image leaves them out. Before, Qt hid whichever series took the place of the
  hidden one, the web showed it again in a chart drawn again, and the app could not tell.

- A filled `PolygonShape` or `CircleShape` of a `DrawingView` can be hatched:
  `fill_pattern=FillPattern.HATCHED`, `BACK_HATCHED` or `CROSS_HATCHED`, on Qt, Textual and the
  web. The lines of a hatch keep their size and spacing at any scale, as the other lines of the
  drawing do.

- `Series.line(..., style=...)` draws a line `DASHED`, `DOTTED`, `DASH_DOT` or `SOLID`
  (`LineSeries.style`, a `LineStyle`), for example a forecast after the measured values, on Qt,
  the web and in a report image. Textual draws it solid, as it does a reference line. Without a
  style, a line is drawn as before: solid, and dashed past the eighth series.

- `TreeView.has_search` shows a search field above the nodes, on Qt, Textual and the web. The
  tree shows only the nodes whose label holds the search, with the nodes under them, and the
  nodes above them expanded (`TreeView.found`). The search changes neither `expanded` nor
  `selected`: emptied, it shows the tree as the user left it. Before, an app needed a field of
  its own and new `nodes`, which lost the nodes that the user had expanded and selected.

- `TableMixin.link_query(row, column)` gives the query of a link cell's page. A table overrides it
  to link to values that no column shows, such as a record's field or the id of the study that the
  table shows.

- On the web, a page reloaded because its session ended, was replaced, or was served by an older
  version says so: in a dialog when the user's last action wasn't done, else in a corner.
  Before, the page came back on its first page without a word, and the click was lost.

- `Router.navigate(..., replace=True)` replaces the current entry of the history instead of
  adding one, on Qt, Textual and the web (`HX-Replace-Url`): a choice that only refines what the
  page shows, such as a run chosen in a list, is no longer one more step for Back.

- `MeshView.fit_camera()` fits the cells drawn again from the side that the user turned the mesh to:
  after a change of `shown_groups` or `other_cells`, the groups are centered without losing the
  user's angle. `camera` also takes a `CameraSide(direction=..., view_up=...)`, which fits the cells
  from any side, and `MeshCamera.side()` gives a camera's side.

- `CellWidget.file_path`, `folder_path`, `save_path` and `path_by` take `restrict_to_roots` and
  `normalize_text`, as the path inputs do. With `restrict_to_roots=True`, Qt and Textual refuse a
  path outside the cell's `server_roots`, typed or picked, with a notification, as the web does.
  `normalize_text` rewrites the text that the user types or picks, once: the cell, `rows` and
  `cell_edited` hold the text it returns, and a `ValueError` it raises refuses the edit.

- A `HorizontalView` and a `VerticalView` take `FILL`, on Qt, Textual and the web: a row or a column
  whose field has `FILL` takes its column's spare height, and gives it to its views with `FILL`,
  such as a log beside a list of runs. A row fills only when one of its views takes a share of its
  width.

- `RecordTableView.expands_on_click`: a click anywhere on a row expands or collapses its detail,
  as its arrow does, and selects the row, on Qt, Textual and the web. A click on a cell that
  edits, on a button or on a link, or with Ctrl or Shift, does what it did. It can't be set with
  `activates_on_click`.

- A `Column` of a `RecordTableView` takes `text`, a function that shows the field's value in
  each cell, such as a size in bytes as "3.4 KiB". The column still sorts and filters by the
  value.

- A content dialog can show a view to read only, with OK alone: `ContentDialogView` takes
  `kind=DialogKind.MESSAGE`, on Qt, Textual and the web. Escape accepts it. Before, its kind was
  always a confirmation, with OK and Cancel. A form dialog refuses `DialogKind.MESSAGE`.

- `MainView.session_restored` is emitted once a session opens again where the user left it, on
  a reload and as a web session comes back from disk (`session_idle`, `session_folder`): after
  `loaded`, with the `SESSION` fields and `state_filepath` set again. A callback of `loaded`
  reads them before they are back.

- On the web, a page can show its content without the card around it, on the window's
  background: `PageView.has_card = False`, or `MainView.has_card = False` for the whole app.
  `Frame(card=True)` marks a frame as a card, such as each section of such a page, which a web
  stylesheet selects by `[data-cui-card]`. Each backend draws it as any other frame.

- `restrict_to_roots` keeps a path field to its `server_roots` on Qt and Textual too, as on the
  web, for a path typed or picked. A form row of a path field shows `outside_roots_text` under
  the field for a path outside the roots, on the web too, and runs its own check only for a
  path inside them. `normalize_text` rewrites the typed text before `path` reads it, such as
  a Windows path typed under WSL. `composeui.core.view` exports `is_within_roots`,
  `path_of_text` and `text_of_path`.

- A mesh's field can have a value per corner of each cell, `FieldLocation.CORNERS`, such as
  a MED file's ELNO stress: two cells that share a point each show their own value there, on
  Qt and the web. `Mesh.from_medcoupling` reads a field on each cell's nodes (`ON_GAUSS_NE`)
  as one, without the other nodes of a cell of higher order.

- `Mesh.from_medcoupling` reads a field on a part of a level's cells, which a MED file's profile
  lists, such as a strain on one group: on the cells or on each cell's nodes. The level's other
  cells have NaN and draw in grey.

- On Qt and the web, hold Shift and drag across a `ChartView` to select an x range.
  Its `range_selected` signal emits the lower and upper values.

- A `MeshView` draws its mesh deformed by a field on its points, such as a displacement:
  `deformation` names the field, and `deformation_scale` magnifies it, on Qt and the web. The
  automatic fit and the preset views fit the deformed mesh. A change of the scale alone draws
  again without making the surfaces again, and the web sends no points for it. The study saves
  both.

- `ColorScale.rainbow()` builds Turbo, a rainbow from dark blue through green and yellow to
  dark red, as simulation tools show a field, beside `sequential()` and `diverging()`.

- `JobSlots.move_ahead(job, can_pass=...)` moves a job waiting for a slot ahead of the waiting
  jobs ahead of it for which `can_pass` is true, e.g. a user's urgent run ahead of the other
  runs of the same session. The other jobs keep their places, and the jobs whose place
  changes report it through their `on_wait`.

- A `Frame` has a `tone`, such as `Tone.ERROR`, which tints its border and its background
  with the theme's color on Qt, Textual and the web, e.g. around an error and its button. The views
  inside keep their own colors. An app's stylesheet changes a tone by its name:
  `QGroupBox[cuiTone="error"]` on Qt, `[data-cui-tone="error"]` on the web.

- A `TabPage` has a `badge`, a short text such as a count, which Qt, Textual and the web show
  after the tab's title. A screen reader reads it with the title.

- Each view has a `tooltip`, a text that Qt, Textual and the web show while the pointer rests
  on the view. A form row shows it on its field. On the web, a toolbar's action adds its
  shortcut to it.

- A `MeshView`'s `camera` takes a `CameraPreset`, such as `CameraPreset.TOP`: the view fits
  the cells that it draws from that side, at its size, as it does for `None`. A study saves
  it. Code that reads the fields of `camera` checks first that it holds a `MeshCamera`. After
  `camera_changed`, it always does.

- `ThemeMenu` lets the user show the app in its light or dark colors, or in the system's
  scheme. Qt shows it in the menu bar, and the palette of a `Theme` follows the user's choice.
  On Textual, its `scheme` follows the theme that the user picks in the command palette. The
  web keeps the Theme menu of its header.

- `run(..., qt_style=QtStyle(...))` gives the Qt app stylesheets of its own (QSS), after the
  theme's, from a folder that also holds their images and fonts. The app sets them again when
  the color scheme changes, and refuses to start on a stylesheet or a font that Qt couldn't
  load.

- Qt takes a `Theme`'s corners and border: `radius_field` rounds the fields, the drop-down lists
  and the buttons, `radius_box` the groups, and `radius_selector` the checkboxes. A theme that
  sets none of them leaves Qt's Fusion style as it was.

- `ConsoleView.line_filter` shows only the lines that it accepts, such as the errors, and keeps
  the others: they show again when the filter changes. Search and Copy all take the lines
  shown, and Save output the whole text.

- `can_enlarge=True` lets the user enlarge a chart, a pie chart, a heatmap, a table, an image,
  a map, a mesh view, or a console to the whole window, then put it back with Escape or the same
  button.
  The other views keep their places. Textual enlarges the view with the `f` key. `enlarge_text`
  and `restore_text` name the button.

- Back and Forward on Qt and Textual: Alt+Left and Alt+Right show again the pages of a router
  shown before, with their queries, as the browser's buttons do on the web. On macOS, Qt takes
  Cmd+[ and Cmd+] instead.

- The `FILL` metadata makes a view field of a main view, a page, or a tab take the height that the
  other views leave in the window: only the view scrolls, not the page. It applies to a
  `ConsoleView`, a `TextEditorView`, a `MeshView`, an `ImageView`, a row, a column, a
  `SplitterView`, and a `TabView`, whose panes and tabs then fill too.

- `ConsoleView.height` sets the height of the console's text in pixels, as `ImageView.height`
  does for an image. Without it, the web still shows about 22 lines.

- Links between the pages of a router. `Router.navigate(route, query)` shows a page with a query
  that says what it shows, such as `{"run": "42"}`, in `Router.current_query`. A `LinkView`, a
  `BreadcrumbView` of `Crumb` items, and a link cell with a route
  (`CellWidget.link(route, query_columns)`) show their page on a click. On the web, they are
  real links to the page's address, such as `/run?run=42`: a middle click, or a click with Ctrl,
  opens the page in a new tab, and so does one on a toolbar entry. The query is in the address
  that the browser's history keeps.

- `ConsoleView.show_line(number, level)` scrolls to a line of the console and marks it across
  the console, in the theme's color of its level, for example the error found in a solver's
  output. The console stops following its end until the user scrolls back to it. `first_line`
  gives the number of the oldest line kept, and `mark` the line marked.

- The Kelmarsh wind farm study extends the dashboard with pages for anomaly review and
  reporting. It saves filters and SQLite annotations in a study file and includes a
  French translation.

- `WebSettings(session_per_tab=True)` gives each tab of a browser a session of its own, rather
  than one session for every tab. The tab's address names its session (`?tab=`), so that a
  reload keeps it, and a new tab, or a copy of the address, starts a new one. A session belongs
  to its browser: another browser at the same address gets a new session.

- The Kelmarsh wind farm example filters real SCADA measurements and shows energy, capacity
  factor, availability, charts, a turbine map, and a table with a CSV download. It includes
  a sample for offline use and runs with uv as a standalone script.

- `Mesh.from_vtk(dataset, groups=())` makes a mesh of a VTK dataset, such as a
  `vtkUnstructuredGrid`, with its fields, without PyVista: the `vtk` extra installs all it needs.
  A group is an array of the cell data that holds booleans, or the 0s and 1s that VTK keeps
  booleans as. `Mesh.from_pyvista` now also takes such a group of 0s and 1s.

- A table's rows can each have a menu of actions: set `row_menu` to a `Menu`. Qt opens it on a
  right click or the keyboard's menu key, Textual on Shift+F10, and the web on a "⋮" button at
  the row's end. `row_menu_opened` emits the row before the menu shows, so that the app enables
  the entries for it, and the entries' callbacks read the row in `menu_row`.

- A `RecordTableView`'s rows can expand to show a detail under them, a view of their own,
  such as a table of an order's parts: override `build_detail`. A click on the row's arrow
  expands it without selecting it. `expanded_rows` and `expanded_changed` hold and report the
  rows expanded, and new records keep their details by `detail_key`. The search finds a row by
  its detail's text (`detail_text`). On Textual, the details show under the table.

- `run(..., theme=Theme(...))` shows the app in its own colors on every backend, with the `Theme`
  and `Palette` of `composeui.core.theme`. Qt takes the colors and the font, draws the widgets in
  its Fusion style, and follows the system's light or dark color scheme. Qt uses readable text
  colors for severity labels and danger buttons, and starts a fresh process if the app's theme
  changes under `--reload`. Textual takes the colors as two themes, `app-dark` and `app-light`. On
  Textual, a log's error and warning now take the colors of the theme in use, not a fixed red and
  orange.

- `Jobs.wait(until=...)` returns once a condition is true, such as a task being over, while
  other jobs go on. A test of a main view that no toolkit shows can then check the app during a
  long job. The job's thread can also make the condition true, such as with an event that it
  sets.

- `MeshView.edge_width` and `MeshView.edge_color` set the width in pixels, 1 by default, and the
  color of the cells' edges, on Qt and the web. Line cells keep their own width.

- `activates_on_click` on a table (`TableView`, `RecordTableView`, `SourceTableView`) opens a
  row with one click, on Qt, Textual and the web: the click selects the row, then
  `row_activated` emits. A double click emits once. A click on a cell that edits, on a button
  or on a link, or with Ctrl or Shift, does not open the row. Qt tints the row under the
  pointer.

- `MeshView.preset_camera(mesh, preset)` gives a camera that shows the whole mesh from a side
  that a `CameraPreset` names: front, back, left, right, top, bottom or iso. An app sets
  `camera` to it, from buttons such as Front, Top and Iso.

- `MeshView.orientation_axes` shows the x, y and z axes in the top right corner of the view, on
  Qt and the web, a dot at each end. A click on a dot turns the camera to look from that end,
  and a drag on the axes turns it as a drag on the mesh does: moves of the user's that
  `camera_changed` reports. The view's image leaves the axes out.

- `FileUploadView.drop_area` shows the view as an area that takes the files the user drops on
  it, with its button inside, on Qt and the web. A folder gives its files of `extensions`, those
  of its folders too, read up to 10 000 files and folders. `drop_text` and `drop_hint_text` set
  the area's texts. Textual shows the button alone, which takes the paths that a terminal
  pastes for files dropped on it.

- `CellStyle.badge` shows a table cell's text in a badge of a `Tone`'s color (neutral,
  info, success, warning or error), on Qt, Textual and the web, such as a run's state. The color
  follows the theme on Qt and the web.

- `NodeMark.RUNNING` and `NodeMark.QUEUED` mark a table's cell or a tree's node as running or
  waiting its turn, on Qt, Textual and the web. The running mark turns on Qt, on the web unless the
  user asks for less motion, and in a Textual tree while the app animates. In a Textual table,
  it stands still. `running_text` and `queued_text` name the marks. On Qt, a screen reader now
  reads a cell's or a node's mark too.

- A `MeshView` saves its image as a PNG file, on Qt and the web, with its Save Image button
  (`save_image_text`). The image holds the title, the mesh as shown and the field's legend, at
  twice the size of the view, on a light background whatever the theme.

- On the web, a page shows the other sessions' writes to a `shared` database without waiting for the
  user's next request. The page asks for them every 2 seconds. These asks don't keep the session
  from going to disk or ending: `MainView.keeps_live` keeps it while its page is open. When the page
  stops asking, it says so, with a link that reloads it.

- `ComboBoxView.has_search` opens the list with a search field, on Qt, Textual and the web: the
  list shows the first `max_shown` (100) choices whose label holds the `search`, and a line that
  says how many more there are (`more_text`).

- `ComboBoxView.opened` reports each time the user opens a list with a search, for an app that
  checks its choices only then.

- `MainView.notify_system(message, kind, title=)` shows a message as `notify` does, and by the
  system while the app's window or tab isn't the one in front: in the notification area on Qt,
  as the browser's notification on the web, and as the terminal's bell on Textual. On the web,
  `ask_system_notifications`, from a click's callback, asks the user's permission;
  `system_notifications` and `notification.permission_changed` say whether it was given.

- `HorizontalView.vertical_align` puts a view shorter than its row, such as a line of text
  beside a button, in the middle of the row's height (`Align.CENTER`) or at its bottom
  (`Align.END`), not at its top. `align` takes `Align.CENTER` too, to pack the views in the
  middle of the row. On Qt, Textual, and the web. On the web, `align` now also packs the views
  of a row whose views with a share are all hidden, as on Qt and Textual.

- `PieChartView` shows the parts of a total as the slices of a pie, clockwise from the top,
  with a legend of their values and shares. Past `max_slices`, the smallest slices go together
  in one slice, the rest. `hole` makes it a donut chart. On Qt, Textual, the web, and report
  images.

- `HeatmapView` shows a grid of values, each cell in the color of its value by a `ColorScale`,
  with the scale's legend under it, on Qt, Textual, the web, and report images. Its
  `HeatmapGrid` labels the columns and the rows with names or numbers, and cells of numbers can
  have different widths. With `show_values`, each cell writes its value, in black or white or in
  `value_color`, when it fits. Qt and the web show the cell under the pointer, and `clicked`
  emits the cell clicked. `chart_figure` and `save_chart_image` take a `HeatmapView` too.

- `Series.histogram(name, edges, heights)` draws a bar across each bin of a histogram, from
  one edge to the next, so that bins of different widths show as they are. Several histograms
  overlay each other, each one showing through, or stack bin by bin with
  `bar_mode=BarMode.STACKED`. The hover shows the bin under the pointer. On Qt, Textual, the
  web, and report images.

- `SwitchView` is a check box drawn as a switch, for a setting that applies at once, on Qt,
  Textual, and the web. It has the fields and the `toggled` signal of a `CheckBoxView`.

- `ColorScale` in `composeui.core.colorscale` gives a value its color between a low and a
  high value: viridis (`ColorScale.sequential`), ParaView's "Cool to Warm"
  (`ColorScale.diverging`), or colors of the app's own. `ColorLegendView` shows a scale's
  colors with round values under them, on Qt, Textual, and the web.

- A table colors a column by a `ColorScale`: `Column(color_scale=...)` on a
  `RecordTableView`, and `column_colors` on a `SourceTableView`. A scale without a range takes
  the range of the column's numbers in all the rows, which `ListSource`, `DataFrameSource`, and
  `SqliteSource` compute with `column_range`. `fill_legend` shows a column's scale and range
  in a `ColorLegendView`.

- A `MeshView` colors its mesh by a field, with the legend of its color scale. A `Mesh` holds
  `fields`, each a `MeshField` of values on the points or the cells (`FieldLocation`), of one or
  several components. `shown_field`, `shown_component` (the magnitude by default), `field_range`
  and `color_scale` choose what the view shows, on Qt and the web. The study saves
  `shown_field` and `shown_component`. `ColorScale.positions_of` gives where the numbers of an
  array fall on a scale.

- `Mesh.from_meshlane`, `from_medcoupling`, `from_mefikit` and `from_pyvista` make the fields of the
  other library's mesh, such as a MED file's displacement or temperature, the fields of the `Mesh`:
  the point data and the cell data of meshlane and PyVista, the cell fields of mefikit, and the
  `MEDCouplingFieldDouble` given to `from_medcoupling(mesh, fields=...)`. `fields=` names the fields
  to keep. A cell's value goes to its cell, and a cell without one has NaN. Of the fields with
  several values per cell, only `from_medcoupling` takes one, on each cell's nodes (a MED file's
  ELNO field). `from_meshlane` leaves them out, or raises a `ValueError` when the app names one, and
  `from_medcoupling` raises one for values at Gauss points.

- `histogram` in `composeui.core.histogram` computes count, percent, or density for bins
  with the edges the app supplies.

- `Mesh.from_meshlane(mesh)` makes a `Mesh` of a mesh of meshlane or meshio, its cell sets as
  groups, for example of a MED file that `meshlane.read` reads. `Mesh.from_medcoupling(mesh)`
  makes one of a `MEDFileUMesh`, with the cells and the groups of each of its levels, of a
  `MEDCouplingUMesh`, or of a structured mesh. `Mesh.from_mefikit(umesh)` makes one of a
  mefikit `UMesh`, with its groups, and `Mesh.from_pyvista(grid, groups)` one of a PyVista
  dataset, each group a boolean array of its cell data. A cell of higher order keeps its
  corners.

- When a backend cannot show a view, ComposeUI logs a warning once per backend and renderer
  key. The warning names the backend and the view class.

- `MeshView` shows a 3D `Mesh` of points, cells and named groups on Qt, in VTK, which the new
  `vtk` extra installs, and on the web, in vtk.js, with the new `mesh` extra (NumPy alone). The
  user rotates, pans and zooms it, and `camera_changed` reports the new `camera`, a
  `MeshCamera`. `shown_groups` shows some groups, each in its color, and `other_cells` the
  other cells in a transparent or opaque grey, or not at all. A study saves the camera, the
  shown groups and `other_cells`. Textual doesn't show it yet.

- `WebSettings(logout_url="/oauth2/sign_out")` shows the user at the right of the web page's
  header, in a menu with their email and a Log out entry, which sends the page to the login
  proxy's logout address. The session stays, as when the tab closes. An app overrides
  `MainView.on_log_out` to ask first or to end the session too, and calls `MainView.log_out`
  when the user can leave. While a job that `on_log_out` started runs, another click on Log out
  does nothing. Once the app called `log_out`, another click on Log out leaves without calling
  `on_log_out` again.

- `WebSettings(user_header="Remote-User")` takes the user from a login proxy in front of the
  server, such as nginx with Basic Auth or OAuth2 Proxy for OIDC, and `MainView.user` gives it
  to the app, a `User`. Its `name` and `email` come from the headers of `user_name_header` and
  `user_email_header`, when the proxy gives them. The server answers 403 to a request that
  names no user. Each user gets their own sessions and `browser_id`, even in the same browser,
  and a saved session opens for its own user only.

- `ChartView.horizontal` lays the bars of a chart of bars alone along its y axis, drawn at the
  bottom, with its x axis down the left side and the first category at the top, for example
  for long names. Grouped and stacked bars, reference lines, hover, clicks and report images
  work as in a chart that stands. A study doesn't save it, as `bar_mode`.

- A task built with `every` repeats its runs, `every` seconds after the end of each one, for
  polling a server, a folder or a cluster: `jobs.task(work, every=30.0)` or
  `view.build_task(work, every=30.0)`. After a failure, the wait grows by `backoff` at each
  failure in a row, up to `max_wait`. A run keeps the result before until its own, and
  `Task.is_repeating` tells whether it repeats. `cancel`, New, Open and closing the app stop
  it, and a `loaded` callback starts it again. On the web, the page polls once each `every`
  while the task waits.

- `TextEditorView` is a box where the user edits the text of a file, such as a solver's input file:
  a fixed-width font, numbered lines, and Tab that indents. A long line scrolls sideways, except on
  the web on a phone, where it wraps beside its number. A bar shows the file's name and the caret's
  line and column. The user saves the text to a file or copies it, and searches it. With a
  `language`, such as `"python"` or an app's own Pygments lexer, it colors the syntax of a text up
  to 50 000 characters, or 1 000 000 with `is_read_only`, which lets the user read, select, copy and
  search the text but not change it. Its `text` is study data, as a text area's. The `pyside6`,
  `tui` and `web` extras now install Pygments.

- A package outside ComposeUI can add a view and its renderers. It defines the view with
  `define_view(renderer_key=...)`, a key that starts with its own name, and declares the
  renderers of each backend with an entry point of the `composeui.renderers` group. See
  [Add a widget from another package](https://ehmoussi.github.io/composeui/technical-guide/extending.html#add-a-widget-from-another-package).

- `MenuButtonView` is a button of a page that opens a list of actions, such as a More button.
  Its `ActionView` and `SeparatorAction` fields are its entries, as in a `Menu`. Qt shows a
  button with a menu, the web a drop-down list, and Textual a list under the button.

- `SourceTableView.export_filename` set to `None` removes Export CSV from the table: the
  web's link, Qt's button and context menu entry, and Textual's key `e`. The web also refuses
  the table's CSV address.

- `ParsedInputView`, with `RowParsedInputView` and `LabelRowParsedInputView`, takes a value
  typed in the app's own format, such as a memory typed as "4 GB" or a time as "1h 30m". The
  app gives `parse` and `format`. `value` is `None` while the text can't be read, and the text
  stays for the user to fix. Once editing ends, the field shows the value as `format` writes it.

- `MainView.browser_id` is a lasting id of the user's browser on the web, the same for every
  tab and every session of that browser. Label with it what the app keeps for all its users, to
  show each browser its own work first. It lasts `WebSettings.browser_ttl` after the browser's
  last visit (14 days by default), and outlives a restart with `session_folder`. On Qt and
  Textual, it is the name of the user's account.

- `MainView.open_folder`, `open_file` and `open_url` open a folder, a file or a page for the
  user, and `display_path` names a path for them. Each one adapts to where the app runs for
  its user: the file manager and the browser of their desktop on Qt and in a local terminal
  (Windows' in WSL), a new tab on the web. Where an action can't work, the page tells the user
  why. `MainView.client`, a `ClientCapabilities` of `composeui.core.client`, says whether the
  user shares the app's files (`shares_files`), whether their desktop is in reach
  (`can_open_on_desktop`), and whether several people use the process (`multi_user`). Textual
  over SSH or `textual-serve` doesn't reach the desktop. A web server on the user's computer
  sets `WebSettings(client=ClientCapabilities.local())`.

- `shared(Database)` declares a database of a `DatabaseModel` that every session of the process
  reads and writes, outside the study. A commit in one session emits the tables' `changed` there at
  once, and in each other session within 2 seconds, on that session's own main thread: once per
  table, however many writes were made. `Jobs.wait` emits them too, so a test can check that a page
  shows another session's write. They don't count as unsaved changes of the study. With `location`,
  the database is kept in a file across the runs, and its migrations run once as the first model is
  built. The process closes the file once no session holds it, and the next model opens it again. A
  callable `location` gives the file as each model is built, such as one in a state folder that each
  test sets. A database's `fill` fills it once, and `ready(job)` waits for it in each session's job.
  `forget()` gives the next sessions a new one. With `read_only=True`, the sessions only read it,
  and a write raises `ReadOnlyDatabaseError`. The Uber pickups example reads its CSV file once this
  way, for every session: its studies keep only the hour, and those saved before don't open.

- `WebSettings(session_folder=...)` keeps the web sessions across a restart of the server. The
  server saves every session there as it stops, and keeps there the key that signs the cookies,
  and the files uploaded to path fields and table cells. With `session_idle`, the idle sessions
  wait there, and survive a crash too. A session that holds what a study doesn't keep, such as
  a running job or a file in an upload view, is lost at a restart. A session idle for
  `session_ttl` while no server ran ends. One server at a time uses a folder, which must be the
  sessions' own.

- `MainView.build_initial_view()` lets apps with required main-view constructor arguments
  load studies, start new studies, and restore state after a reload or web session hibernation.

- `VerticalView`, `HorizontalView`, and `GridView` take a `frame=Frame(...)`. It draws a border
  around their content on Qt, Textual, and the web, with an optional title.

- `run(..., web_style=WebStyle(...))` gives the web app a look of its own: a `Theme` of light
  and dark `Palette` colors, corners, borders and font, and stylesheets with their fonts and
  images from a folder. A text color and its background must keep a contrast of 4.5:1. The
  server refuses to start on a stylesheet that the page couldn't load. The page's parts carry a
  `data-cui` attribute for the stylesheets to select, and a button a `data-variant`.

- `DownloadView.prepare` reads the views at the click, on the main thread, and returns the
  arguments of `content`, which can run in a job. It refuses the click with a `ValueError` or
  an `OSError`, which an error notification shows. `DownloadView.enabled_if` gives the button
  a condition of its own, such as a selected row: the end of a download no longer enables a
  button whose condition is false.

- `MainView.notify(message, kind)` shows a message above the page, with its severity, on every
  backend: a warning or an error stays until the user closes it, an information goes after
  `notification.timeout`. `clear_notification()` removes it, and `notification.closed` emits
  when the user closes it. The web reads it out to screen readers and keeps it in view below
  the header. A study never saves it.

- `composeui translations` checks an app's translation catalogs, with the options of
  `python -m composeui.core.translationcheck`. It takes the main view's file, such as
  `composeui translations app.py`, or its module and class. Both commands now refuse a class
  that isn't a `MainView`, or an empty or a relative module name, with a message, where the
  check failed with an error.

- `python -m composeui.core.translationcheck --strict` also fails on the entries that no code
  uses, and `CatalogReport.is_complete` tells whether a catalog has none.

- `FileUploadView(multiple=True)` takes several files in one choice, on every backend.
  `files_uploaded` gives them together, and `files` holds them. Qt and Textual give the user's
  own files. The web keeps the files of a choice in one folder, under their own names when every
  system can hold them, so a file can name another one. On the web, the choice is kept whole or
  refused whole, and `max_upload_size` limits the files together. Textual's picker marks the
  files with Space or Ctrl+click.

- `join_text(separator, parts)`, in `composeui.core.view` and `composeui.core.translation`,
  joins text that follows the language: `MainView.set_language` translates the separator and
  the parts again, then joins them again. `str.join` gives text that stays in its language.
- `Task.disables(*views, enabled_if=...)` keeps a view's own condition, such as a path to fill
  first: the views are enabled only while the task is not running and the condition is true.
  Before, an app that set `is_enabled` itself saw the end of each run enable the views again.
- `JobSlots`, in `composeui.core.jobs`, lets at most a number of jobs run a block at once, for
  every session of the process. The other jobs wait in line, first come first served, and
  `on_wait` gets each job's place. A job canceled while it waits leaves the line.
- `DownloadView.content` can return a `DownloadedFile`, whose name and media type replace the
  view's `filename` and `media_type`: an app names the file at the click, for example after the
  selected run.
- `TableView.cell_edit_applied` emits the row, the column and the cell's text once the table
  holds the user's edit. `cell_edited` emits before, while the table still holds the old text.
  The new signal doesn't emit for an edit refused or answered with other rows.
- `DialogView.is_destructive`: a confirmation that loses something once accepted puts the
  focus on its reject button, so Enter rejects it. Its accept button shows as dangerous, on
  Qt, Textual and the web.
- `DialogView.ask(on_accept, on_reject=None)` opens a dialog and calls one of the functions
  once the user answers, and `forget()` closes it without calling either. An app no longer
  keeps what each confirmation is about in a field of its own.
- `Task.progress_reported` emits each progress value of a task's run once, for output that
  a callback appends. `Task.changed` also emits for a start, a cancel and an outcome.
- `upload_folder`, on `FilePathInputView` and on `CellWidget.file_path` and `path_by`, keeps
  the file that the web uploads in a folder of the app, such as the study's folder, under a
  name that no file there has. The session never deletes it, so the app no longer copies the
  upload before the session deletes its copy. Qt and Textual pick the user's own file, as
  before.
- `Job.raise_if_canceled()` stops a canceled job's function with `JobCanceledError`.
- `Job.run_process(command)` runs a program from a job and returns its exit code. It passes
  the output and the errors to `on_output` as text, decoded from `encoding` (UTF-8 by
  default), or the errors apart to `on_errors`. It stops the program when the job is canceled,
  after a `timeout`, when a callback raises, and when the app exits. On Linux and macOS, it
  also stops the programs that the program started. On Windows, it stops only the program
  itself.
- The search of a table's filter bar has a button that empties it, shown while the search
  holds text: Textual and the web now have one, as Qt had. On Qt and Textual, Escape in the
  search also empties it, as it already did on the web in browsers such as Chrome. When the
  search is already empty, Escape works as before, for example to close a dialog.

### Changed

- **Breaking:** the new names of the views can't name an app's own fields. A `MainView` that has a
  field `user`, `client`, `time_zone`, `browser_id` or `system_notifications` raises an
  `AttributeError` as it is built, and one that has a field `session_restored` raises a `TypeError`.
  A field `notification` takes the place of the one in which ComposeUI shows its failures. In a
  `VerticalView`, a `HorizontalView` or a `GridView`, `frame` is the border around the content.
  Rename such a field.

- The result of a job started with the study, such as a task that repeats, makes the app read the
  whole study only when a callback sets a field that the study saves. Before, the app read it at
  each result, also when a callback only set the text of a `LabelView`. An object that a callback
  changes in place, such as a record, can now leave the study with unsaved changes: set the field
  to a new value.

- On the web, a session keeps the widgets of the last three pages shown, and makes those of the
  others again as they show, from their views: an app with many pages takes less memory per user.
  The page comes back as the user left it. `WebSettings(kept_pages=...)` changes the number, and
  `None` keeps them all. A tab that still shows a page whose widgets went, as another tab of its
  session showed other pages, reloads at its next action and says that the action was lost.

- On the web, a drag on a chart zooms into a rectangle when it is diagonal, and along one axis when
  it is flat. A chart of categories zooms too. Before, a drag zoomed the x axis of numbers only. New
  bounds, or another scale, of an axis show over the user's zoom, as on Qt.

- On the web, Save Image over a chart is an icon, named by its tooltip. A disabled chart takes no
  zoom, as on Qt.

- **Breaking:** each kind of chart series has its own class, with the options of that kind only:
  `LineSeries` (with `fill`, `fill_color` and `step`), `ScatterSeries`, `BarSeries` and
  `HistogramSeries` (with `ends`). `Series.line`, `scatter`, `bars` and `histogram` make them, as
  before, and `Series` is their base class. `ChartView.series` is a `list[AnySeries]`. mypy now
  refuses an option of another kind, such as `step` on dots. This breaks code that makes a
  `Series(..., kind=...)`, or changes a series' kind with `attrs.evolve(series, kind=...)`: make a
  new series with the function of its kind instead. A list of a chart's series typed `list[Series]`
  becomes `list[AnySeries]`. A series' `kind` still names its kind. A study saved before opens as it
  did.

- A study no longer saves the status bar's message, as it saves no notification. Before, an
  Open, an autosave restored, a web session woken from disk or a `--reload` showed the message
  again, and no timer cleared it. A message on a page's status bar was also an unsaved change.
  New and Open clear the message of every status bar, also one shown with a `timeout` of 0.
  An autosave restored, a woken web session or a reload starts with none. A study saved by an
  older version still opens, without its message.

- The web backend writes a response that changes many widgets faster, such as one that shows or
  clears the checks of a large form. It escapes the values of its templates without making a
  `Markup` object for each, and writes the optional marks of a log, such as a failed form
  check's, in its template. A widget that it swaps again keeps the attributes of its root, about
  150 bytes in its session, and each widget 8 bytes more. It looks for the widgets that a changed
  widget holds only in those that hold others. A server answers about a fifth more such requests
  a second.

- An app, and the first session of a web server, start faster and keep less memory. The mark of
  unsaved changes taken at the start, and a study's first save, make the writer of the views'
  state once per view class rather than once per view. On the web, the first page of an app of
  20 pages of 10 rows takes 73 ms rather than 262 ms, and the server keeps 3 MiB less.

- A web app starts about 100 ms faster and takes about 4 MiB less memory: ComposeUI imports
  Narwhals only when the app shares data with `@shared_data`, and its SQLite model only when
  the app uses a database.

- A web session no longer keeps memory for each post of its pages. To refuse a post sent twice,
  a page kept the numbers of its last 1,024 posts: about 105 KiB after 1,000 posts, for each of
  up to 32 pages a session. It now keeps the highest number, and the numbers below it that the
  page may still send, at most 64: about 120 bytes when the posts come in their order, and at most
  about 4.5 KiB when posts go missing or the session learns of the page after its first posts. A
  post sent twice is refused however many posts came between.

- On the web, a table writes its rows of plain text faster: the cells without a style, an editor or
  a widget. A table of 25 rows and 6 columns renders in 0.5 ms rather than 2.1 ms. The other views
  gain too, as the backend fills its HTML templates and escapes their values faster.

- On the web, an event no longer searches all the children of the main view for its router:
  its cost no longer grows with them. A click on a main view of 10,000 labels takes 48 µs on
  the server rather than 2.2 ms.

- On the web, a click that changes many widgets takes less time on the server: about 15% less
  for 100 or 400 labels, and 8–11% less for a form of mixed fields. The root tag of a widget
  shown without a tooltip or an Enlarge button is written in one step.

- ComposeUI's colors and shapes: ink on a cool gray paper, without a color of its own, in
  place of the indigo palette, so that the app's data and states carry the colors. The status
  colors are muted and each reads as a text on the page, rounder corners and no shadows. They
  are the colors a `Theme` takes for those it leaves out, on every backend. On Qt, a status
  color is a label's text color when it reads on the window and the fields.

- On the web, the page and its boxes are one surface, with hairlines between them: the page's
  views have no card around them, a group of rows no gray background, and a dialog a hairline
  that sets it apart in the dark theme. A secondary button is a hairline on the page. The
  keyboard's focus and a field being typed in have an ink outline of 2px at their edge, in the
  error color for an invalid field. Numbers take figures of one width.

- On the web, a slider has a thin track and a round handle, its fill as thin as its track.

- The charts' series and a pie's slices take eight muted colors, the same on every backend,
  each stepped for the light or the dark theme and told apart with color blindness too. On
  the web, they no longer take the theme's colors, such as `primary` and `warning`: a `Theme`
  changes no series' color. On the web, a chart, a pie chart and a heat map have a frame of
  their own, a hairline around their title, plot and legend.

- ComposeUI's font is Hanken Grotesk, which it ships, on the web and on Qt for an app with a
  `Theme` that sets no `font`.

- ComposeUI's logo: a tall block and a block beside an empty slot, views laid out with room for
  one more. An app's default icon (`MainView.app_icon`) is the mark on a tile of ink. The web's
  header draws it in the text's color, which follows the theme picked in its menu.

- On the web, a table's cell keeps its text on one line, and ends it with "…" past 20rem, as
  Qt does past its column's width. A long path no longer widens its column, and a long text no
  longer makes its row tall. On hover, a tooltip shows a text that was cut.

- On the web, a chart whose points change takes the new points without being drawn again. It
  keeps the user's zoom and the series that the user hid in its legend, and a live dashboard
  updates faster. A change of its series, axes or theme still draws it again, at the user's
  zoom, as does a change of the points of stacked bars or of a histogram.

- A reactive method runs after the reactive methods that set its inputs, once for their
  changes. Before, it ran in start order, then again with the new values: a method defined
  before the one that sets its input showed a stale value, then ran twice. At start-up,
  ComposeUI still runs such a method twice, and emits a `ReactiveOrderWarning` that names the
  method to define it after.

- On Textual, a table cell's mark keeps its color on the cell's `background`, as it does on Qt
  and the web.

- On Qt, a chart prepares what its hover shows once per drawing, not at each move of the mouse:
  3 ms rather than 54 ms per move over 3 series of 200,000 points.

- On Qt, a table selects rows that follow each other as one range: 11 ms rather than 9 s to
  select 50,000 rows.

- A `DataFrameSource` without an `id_column` reads a window of cells from the rows at their
  positions, rather than compare every row's id: about 0.9 ms rather than 7.5 ms on a frame of
  1,000,000 rows.

- A `TableView` finds its selected rows in new `rows` in one pass over them: 33 ms rather than
  2 s for 20,000 rows with 2,000 selected.

- A table's Export CSV and `frame_content` write a header or a text that a spreadsheet would
  run as a formula, such as `=1+1`, after a `'`, which the spreadsheet reads as text: such a
  value can come from another user. They write a `'` after a `;` before such a formula too, as
  in `a;'=1+1`: a spreadsheet whose lists take `;` cuts the cell there. They do the same after a
  carriage return, which pandas writes outside quotes before Python 3.12.
  `SourceTableView.csv_escapes_formulas` and `frame_content(..., escapes_formulas=False)` keep
  the exact values.

- The web server compresses each of the page's scripts and its stylesheet once, not at each
  download, and the browser keeps them without asking again until their content changes. Before,
  each download compressed its file on the server's event loop, while every session waited.

- The web compresses its pages and their updates at gzip level 1, not 9. A page of 8 charts of
  4,000 points (860 KiB) now takes 22 ms to compress instead of 139 ms, for 4% more bytes, and
  21% more at 1,000 points. The compression runs on the server's event loop, so the other
  sessions' requests waited for it too.

- A web server with many sessions in memory answers nearly as fast as one with few. A request no
  longer checks the expiry of every session: it checks its own session, and all of them at
  most once a second, or when a full server needs a place. So while requests come, an expired
  session can stay in memory or on disk up to a second longer. But a request never gets it,
  and it never keeps another session out of a full server. With 3,000 sessions and 32
  clients at once, the events per second go from 267 to 1,059, against 1,085 with 32 sessions.

- A session keeps the text of a console, with its colors, and the files of an upload view. So
  an idle web session that shows them now goes to disk (`session_idle`), and survives a restart
  (`session_folder`). A `--reload` keeps them on every backend, and the search typed in a check
  list or a multi-combobox too. A console or an upload view in a `ListView` still keeps its
  session in memory.

- For a type check, such as mypy or Pyright, `filtered` of `composeui.core.dashboard` returns
  the type of the frame that it filters, such as a pandas `DataFrame` or a Polars `LazyFrame`.
  It returned `Any`.

- A type check, such as mypy or Pyright, refuses `run(..., setup_model=...)` without
  `build_model`, which fails when the app runs, and a `setup_model` whose model is not the one
  that `build_model` builds.

- A type check refuses `column_filter(cls, ...)` with a view that can't filter a column, such
  as a `ComboBoxView`, which fails when the app filters. The filter views keep their own type.

- A type check refuses `signal.connect(callback, now=True)` with a callback that needs the
  signal's arguments: `now` calls it without them. A callback with defaults for them passes.

- **Breaking:** a dict that a view holds, such as a table's `filters` or a choice's `values`, can't
  change in place: `x[k] = ...`, `update`, `pop` and the like raise a `TypeError` that names the
  attribute. Such a change reached no renderer and skipped the attribute's checks, so a table kept
  its rows after a filter changed in place. Set a new dict instead: `view.filters |= {0: "Ada"}`, or
  `view.filters = {**view.filters, 0: "Ada"}`. This applies to every field, also one that no
  renderer shows, such as `ActionView.data`, and to the lists and dicts inside a view's list or
  dict. A subclass of `dict`, such as a `defaultdict`, stays as it is.

- **Breaking:** the lists and dicts of the items that don't change can't change in place either: the
  `x` and `y` of a `Series`, the `points` of a `PolylineShape` or a `PolygonShape`, and the
  `extensions` and `editors` of a `CellWidget`. Such a change reached no renderer, and a series' `x`
  could outgrow its `y`. Make a new item instead, with `attrs.evolve`.

- **Breaking:** the web backend serves its own addresses under `/_composeui/`, such as
  `/_composeui/static/` and `/_composeui/jobs`, and the pages keep `/<route>`. So a page's route can
  be `icon`, `jobs`, `reload`, `state`, `static` or `widget`, and only `_composeui` is refused.
  Change a proxy rule or a link that names one of the old addresses. A tab left open on a page of
  the previous version reloads at its next request.

- **Breaking:** `DatabaseModel` replaces `SqliteModel`. A `SqliteDatabase` declares the tables,
  `schema_version`, `migrations`, `open_time_limit` and `pragmas`. The model declares the
  database with `per_session`, which the study saves and opens, and declares no table of its
  own. A model declares at most one `per_session` database. To update an app:

  ```python
  # before
  class PipeModel(SqliteModel):
      runs = table(Runs)

  # after
  class PipeDatabase(SqliteDatabase):
      runs = table(Runs)


  class PipeModel(DatabaseModel):
      study = per_session(PipeDatabase, data_name="data.sqlite")
  ```

  The callbacks reach the tables through the database: `model.study.runs`, not `model.runs`.
  A model's methods use `self.study.connection()` and `self.study.reading()`. `data_name`
  keeps the file name of the studies saved before. Without it, the study names the file
  after the model's attribute (`study.sqlite`).

- On the web, the console's Copy all button shows "Copied" after a successful copy.
  The button keeps its width.
- On the web, a `SplitterView` shows a grip where the pointer meets the divider. The grip
  stays in the center on touch screens and when the divider has keyboard focus.
- On the web, the underline slides to the tab you click without delaying selection. It moves
  without animation when you use the keyboard or your browser requests reduced motion.
- A `DownloadView` whose file can't be made says "Can't make the file", without the name of a
  file that was never made. Without `in_job`, an exception of `content` now shows an error
  notification too, as in a job, where it went up through the click. A programming error, such
  as a `TypeError`, still goes up.

- ComposeUI's own failures show in the notification, no longer in the status bar, where they
  went after 3 seconds: a study, a file or an export that can't be opened or saved, a failed
  autosave, a refused upload, a table's cell that doesn't parse, and a model's refusal
  (`refusing`). The status bar keeps the successes, such as "Saved". A test that reads such a
  failure reads `main_view.notification.message`.
- **Breaking:** `FileUploadView.file` is now a read-only property: the first of `files`. Set the
  files with `take_file`, `take_files`, or `clear`.
- On the web, a `LabelView` keeps the line breaks of its text, as Qt and Textual do.
  Before, the browser showed each line break as a space.
- The main view's questions before it replaces a file or discards unsaved changes are
  destructive: Enter now cancels them, instead of replacing or discarding.
- A `SqliteSource` reads its rows' order from SQLite as JSON text, not one row at a time, when
  SQLite is 3.44 or newer. Sessions that sort or filter large tables at once no longer slow each
  other down: with 4 sessions, sorting a million rows takes 3.3 s instead of 132 s. A session
  alone takes up to 1.5 times as long to sort more than 100,000 rows. Ids that JSON can't hold
  exactly, such as real numbers and blobs, are still read one row at a time.
- On Qt and Textual, what jobs hand to the main thread while it is busy comes to it
  together: each progress value is still emitted, and the reactive methods run once after
  them, not once per value.
- **Breaking:** the web server's limits move from class variables of `WebApplication` to
  `WebSettings`. `run(..., web_settings=WebSettings(session_ttl=..., session_idle=...))` sets them,
  so an app that uses `run` no longer keeps the defaults. A `WebApplication` or a
  `WebModelApplication` takes them as `settings=`. An app that set `session_ttl`, `max_sessions`,
  `session_idle`, `max_saved_sessions`, `max_download_streams`, `max_session_download_streams`,
  `shutdown_timeout` or `filter_patterns` in a subclass now passes them in a `WebSettings`: a
  subclass that still sets one fails with a `TypeError`.

- With `--reload` on Qt and Textual, a change while the app still starts runs a new process with
  the changed code at once. Before, the supervisor waited 5 seconds for an answer that the app
  couldn't give yet, then stopped it.

### Fixed

- The web server refuses a form of more than 1,000 fields, or with more than 16 KiB of headers in a
  part, before it reads them. Before, on Python 3.9, a request of a few MiB made for it kept the
  server busy for 7 to 13 seconds, while every session waited. No release of Starlette for Python
  3.9 refuses such a form.

- On Python 3.10 and later, the `web` extra needs Starlette 1.3.1 and python-multipart 0.0.31 or
  later, which fix known vulnerabilities. Before, an upgrade of ComposeUI kept older versions.

- On Qt, closing the window while a job runs no longer aborts the process now and then, with
  `Fatal Python error: _enter_buffered_busy` and code 134. The window's close now cancels the
  jobs, as the Exit action does. On Qt and Textual, an app that ends waits for its canceled jobs
  before its model closes, 5 seconds at most. Before, a job still reading the model could fail with
  `Cannot operate on a closed database`.

- On Textual, the search of a `ConsoleView` gets the keys that arrive at once with its shortcut,
  `/`, such as over a slow link. Before, the console lost them. The footer no longer offers a
  console's search while the user is in it.

- On the web, a browser whose cookies never come back to the server, as it refuses them or a proxy
  removes them, gets a page that says that the app needs cookies. Before, each click reloaded the
  page and did nothing, and an app that runs a job as it opens reloaded without end. Each load kept
  a session until `session_ttl`, and such a tab could fill `max_sessions`: the next users got an
  error (503).

- A `ConsoleView` goes on following its end after its size changes, such as when the user makes the
  window smaller. Before, on Qt and Textual, a smaller console no longer showed its end, and new
  lines did not scroll to it. On the web, the end showed again only with the next line. A console
  made taller no longer starts to follow its end when the user had scrolled up to read.

- A form dialog or a content dialog that opens again runs again its checks that show an error.
  Before, an error of the last opening stayed on a value that the app had replaced, and the user
  could not press OK.

- On Qt without a `Theme`, a disabled `ButtonVariant.DANGER` button is gray, as any other disabled
  button. Before, its text stayed red, as if the user could click it.

- On Qt, a `TableView`'s or a `RecordTableView`'s column whose widget is `CellWidget.check_box()`
  is as wide as its box or its header, and the other columns share the rest. Before, it took as
  much width as each of them.

- On the web, the list of the server's files of a table's path cell closes when the app moves,
  changes or removes its row. Before, the path picked went to the row that had taken its place.

- A change of language no longer breaks a `SourceTableView` that showed text translated with `tr`.
  Before, its next read raised an `AttributeError`, and Qt could crash. The table now asks its
  source for the rows again. Its cells show the text that the source gives: to translate the text
  of records, give the source new ones in `retranslate`.

- On Qt and Textual, the filter bar of a `SourceTableView` shows the names of its columns in the
  new language after a change of language, and Qt draws the headers and the rows again at once.

- On Qt and Textual, a `TableView` and a `RecordTableView` show new `headers` at once, in the table
  and in the filter bar, for example after a change of language. Before, they kept the previous ones
  until the rows changed. The filter bar of every table also shows new `filter_texts` in its filters
  and its count.

- On Qt and Textual, a `RecordTableView` no longer raises an `AssertionError` when the app removes
  a column that the user filtered. On every backend, it no longer raises one when the table is
  sorted by that column too.

- On Textual, an `IntInputView` checks the text typed against a `minimum` or a `maximum` that the
  app changes. Before, it kept the previous one.

- On the web, a click or a key on a part of the page that the server just changed always acts,
  such as a click on a choice as soon as a search shows it. Before, the page lost it during the
  first 20 ms or more.

- On the web, a view shared between sessions, such as one kept in a module, raises a `ValueError`
  when a second session shows it. Before, that session showed the first one's view, and refused
  each action on it. When the view is on a page, the page stays not built, and the others work.
  Build one view for each main view.

- On the web, disabling a `Menu` disables its actions, as on Qt. So does disabling or hiding the
  page that shows the menu. Before, they still acted. A change of a menu's actions on a page or a
  tab not shown no longer sends the browser a fragment that the page has no place for.

- On the web, the Open action of a `FileMenu` on a page or a tab shown later, or in a list's record
  added later, offers the app's files only. Before, its file picker offered every file.

- On the web, a `SourceTableView` comes back where the user scrolled it when its page shows again
  or is loaded again, or when the table is drawn again. Before, it showed an empty frame until
  the user scrolled. With the app open in two tabs, each tab shows the rows scrolled to in it.

- On the web, a long scroll of a `SourceTableView` after a click on a row stops where the user
  scrolled. Before, it could jump to the last rows.

- On the web, a dialog that the app opens from a hidden container takes the user's input, as on Qt
  and Textual. Before, it showed, but the text typed in it was refused, and OK accepted the dialog
  without it.

- On the web, a dialog that the app replaced on a page or a tab not shown yet, or whose record it
  deleted there, takes no more input and answers, and leaves the browser once that page or tab
  shows. Before, it took them until the session ended.

- On the web, a dialog in a disabled container, on a page or a tab not shown yet, takes no input
  and no answer, as once the page shows. Before, it took both. It shows disabled from its next
  change, or once the page is loaded again.

- On the web, the dialog of a record that the app removed, then gave back with the view that it
  kept, opens in the browser also when the page was loaded in between. Before, it stayed closed
  until the page was loaded again.

- On the web, a table's row of empty cells is as high as a row with text, as on Qt. Before, it was
  half as high, and hard to double-click in an editable table.

- On Qt, Enter in a table cell that the user edits only keeps the text. Before, it also emitted
  `row_activated`. In a dialog, it pressed OK before the text reached `rows`, so the text was lost.

- On Qt, a check box of a table takes the user's click after new `rows` arrive while a cell is
  edited, such as at the end of a job. Before, the change did not reach `rows`.

- On Textual and the web, a shortcut that two actions share runs the one shown, such as a Stop
  shown in place of Run, as on Qt. Before, it did nothing on the web when the hidden one came
  first in the page. On Textual, the first action kept the key: hidden, it ran all the same.
  The shortcut of a hidden action of a menu or a toolbar does nothing on Textual now, as on Qt
  and the web.

- With `--reload` on Windows, a file that another program, such as an antivirus, holds for a
  moment no longer stops a reload. Before, the Qt app could say that the changed code failed, and
  keep the previous code. `--reload` could also stop with an error and close the app, or stop
  reloading until it was started again.

- On Qt, a click on the legend of a chart, which lies over its plot, no longer emits `clicked` with
  the point under it, and the hovered values leave out the hidden series.

- On the web, Save Image works on a zoomed chart where every series of a y axis is hidden. Before,
  the download failed.

- On the web, an upload replaced by its field's next upload, or cleared, stays until the session
  ends while another view shows its path: an upload view that the app gave the files to, a path
  field or a table's path cell where the app copied the path. Before, the session deleted the
  file once the jobs were over. A table cell's upload whose path the app copied to another view
  stays too, until no view shows it: before, the table's second next upload deleted it.

- On the web, a woken session keeps the uploads of path fields on pages not shown yet. The page that
  the user was on is such a page too: the session shows it after it wakes. Before, such a field's
  next upload left the last one on disk until the session ended.

- On the web, a log axis has its ticks at round values from any bound. Before, a bound just under
  a power of 10 drew them at 11, 22 and 55, or stopped the page's script from under 0.1, such as
  `Axis(scale=Scale.LOG, minimum=0.0995)`.

- On Textual, a chart whose axis' bounds leave a whole series out shows its other series, and
  leaves that one out of its legend. Before, the app stopped with an `IndexError`.

- On the web, a zoom on a chart's log x axis shows the part that the user dragged across. Before,
  the axis went on to the powers of 10 around it: a drag from 4 to 16 showed 3 to 100.

- On Qt, a double click on a chart shows all its data again after a zoom, as the documentation says.
  "View All", in the context menu, does too, and the chart then follows its data again. Before, a
  double click did nothing, and "View All" showed only a part of a chart's data.

- A status bar's message on a page not built yet clears on Qt's GUI thread, and on the web under the
  session's lock, with the session's other changes. Before, its timer cleared it on its own thread.
  A reactive method that read the message ran there too, and on the web the views that it changed
  never reached the page. On the web, a message that times out while its session is built, such as
  one that `setup_session` shows in the main view's status bar, clears too once the session is
  rendered, under its lock.

- On the web, a click or a field's change sent from a page left open in another tab, or that
  arrived late, could act on another record of a list: a view built since could take the id of
  a view gone. Now a session never gives an id twice, and such a post is refused. A table's
  CSV, a console's text and a chart's image are refused to a page that a session before a wake
  or a restart served, rather than sent to it, or sent as the page.

- On the web, a record's view that a list's `build_item` gives back, such as one an app keeps in a
  cache, takes the user's clicks and changes again once shown. Before, its controls answered 404
  until the page reloaded, and a change of it while gone sent a fragment that the page had no place
  for.

- On the web, Open and Save refuse a post from an action that code disabled or hid since the
  page showed it, as the other events do. Save then sends no file and shows a notification.
  An upload to a hidden file field or table is refused too. Before, they acted.

- On the web, the page shows the language, the title and the page that a job's callback
  changed, with the next poll of the jobs or a widget's refresh, such as the status bar's.
  Before, the poll left out the language and the title, and the widget's refresh all three.

- On the web, Open shows the study it opened by swapping the views that changed, as the answer
  to the discard question already did. Before, Open reloaded the whole page.

- On the web, the page shows what Open's and Save's own `triggered` changed, such as another
  page. Before, Open dropped these changes when it refused the file or asked to discard
  unsaved changes, and Save dropped them always. The browser then showed the previous page at
  the new page's address.

- On Textual, an app starts when a job of `loaded` ends before the app runs and fills a field,
  such as an `InputView`'s text or a table's search. Before, the app stopped at its start with
  a `NoActiveAppError`.

- On Textual, a drop-down list that code adds to a `ListView` and then changes in the same
  callback shows the change. Before, the change failed with a `NoMatches` error.

- On Textual, the page scrolls to the views under a long table in a page, a tab, or a
  `VerticalView`. Before, the table took more lines than the page had, and the views under it
  stayed out of reach. There, a table is now as tall as its rows, but not taller than the
  terminal. A `SourceTableView` there no longer takes all the free lines for a few rows.

- On the web, the browser's own file input of a `FileUploadView`, a `FilePathInputView`, a table's
  file path cell, an `OpenFileAction` and a `PickFileAction` never shows. It stays hidden when an
  app's stylesheet sets the display of its inputs, and when the page's stylesheet doesn't load.
  Before, its "No file chosen" text could show and cover the next view. A `FileUploadView` with an
  empty `empty_text` and no file is now as wide as its button. Before, its empty name took a gap in
  a row.

- On Textual, a tab that code shows with `current_index` before a dialog's screen first shows,
  or while it opens, shows in the dialog. Before, the dialog showed its first tab, set
  `current_index` back to 0, and emitted `current_changed` as if the user had picked it.

- A dialog held by a `VerticalView`, a `HorizontalView`, a `GridView`, a `SplitterView`, an
  `ExpanderView`, a `FormView` or a `ListView`'s record opens over the window and takes no room
  in its holder. Before, Qt laid it out inside the holder, across the window's width, and the
  web drew it twice: in the holder and at the end of the page. On Textual, a dialog of a record
  added while the app ran never opened. A record's dialog closes when its record goes, with no
  answer, on every backend. A `SplitterView`'s `panes` and `sizes` and a
  `GridView`'s cells now leave its dialogs out: a dialog needs no `GRID_POSITION`, and `sizes`
  holds no share for it.

- A form checks the rows inside its other views, such as a `TabView`'s tabs, a
  `VerticalView`, a `HorizontalView`, a `GridView`, an `ExpanderView` or a `SplitterView`.
  `check` runs their checks, `is_valid` counts them, and a form dialog's OK follows them. Before,
  only the form's own rows and nested forms counted, so OK accepted a form whose field in a tab
  failed. `FormView.field_rows` now holds these rows too. When OK refuses and no failing field
  shows, the dialog shows the tab of the first one, or expands its section.

- When a dialog's buttons don't fit on one line, they wrap onto the next line, on the web and on
  Textual. Before, the web's row grew past the dialog's left edge and cut its first button, and
  Textual hid the buttons past its right edge, OK among them. A Textual message dialog first
  widens to show its buttons on one line, up to 80% of the screen.

- On the web, Escape closes the list of a `MultiComboBoxView` and the header's menus. Before, only a
  click outside closed them. In a multi-combobox's search field, Escape no longer clears the text.

- On the web, the open list of a `MultiComboBoxView` is as wide as its choices, up to the window's
  width. Before, it was as wide as the closed list. In a row without shares, that is the width of
  the chosen label, such as "None", which cut the search and the labels. A list wider than the room
  on the right moves left to stay in the window.

- On the web, a page that code shows outside a request, such as in a job's `finished` callback,
  now changes the page's address too. Before, the update that showed the page left the address
  of the page before it, so a reload or a bookmark went back to that page.

- A message that clears by itself, from `StatusBar.show_message`, no longer keeps the process alive
  until it clears. Before, a desktop app closed just after such a message, or a script that showed
  one, ended only once its timeout passed.

- On the web, the notification that refuses an upload, such as files larger than
  `max_upload_size` together or a file of another type, shows in the app's language. Before, it
  showed in English. ComposeUI's French catalog translates it.

- The Theme menu of the web page's header shows in the page's language, and changes with it,
  as the Language menu changes it. Its choice stays marked.

- On the web, a click on a cell's button or link, a check box, a drop-down list or a file path
  of a page that no longer shows the table's rows acts on no row. Before, when new rows had
  come since, such as from a job, it acted on the row now at the same index. The table shows
  its rows again. A check or a choice that the user makes brings its row back with its new
  cells, so the row takes the user's next click, and its links show their new addresses.

- On the web, an update no longer lays out all of the page's text again. The page's script
  set the page's language after each change, even to the same value, and the browser then laid
  out the whole page: on a page of 1,000 labels, an update of 200 of them spent 12 ms on the
  layout rather than 5 ms.

- On the web, an update that changes many views at once shows in a time that grows as their
  number. Before, it grew as its square: 1,000 labels changed by a job took 4.7 s to show, and a
  page whose labels changed several times a second fell behind, to one update every 3 s. htmx
  is patched for it, until htmx 4.

- A table's double click opens the row that the user pointed at when a `selection_changed` callback
  gives new rows, or sorts a `SourceTableView`. Before, it opened the row now at that position, or
  on Qt nothing; on the web, a double click's second click selected the row that had moved under the
  pointer. Enter does the same on a `TableView`; on Qt, the keys go on from the row selected after
  new rows, as on Textual. The row selected opens, wherever it moved; in a table that selects
  several rows, such a gesture opens nothing.

- A `DataFrameSource` finds a text that a search or a text filter copies exactly, such as
  "Straße", or "İstanbul" in a PyArrow table or a pandas column that PyArrow holds. Before, the
  typed text was casefolded ("strasse") but the frame's library lowered the cells ("straße"),
  so that text found nothing. The frame's library now lowers the typed text too, as it lowers
  the column's cells. A text's `Filter` keeps the text as typed in `typed`.

- On the web, a tab left open on a page of an older version of ComposeUI reloads once, at its
  next request to an address that changed, such as a click or a poll. Before, the server
  answered 404, which htmx doesn't show: the click did nothing until the user reloaded the
  page. This also applies to tabs opened before this version.

- On the web, Save from a page that is no longer current opens a page in the app's look. It says
  that the study wasn't saved, with a link back to the app. This applies to a page of an
  older version, a page of an ended session, and a page of a session woken from the disk. The
  page says whether the unsaved changes are lost. Before, the tab went back to the app's page
  with no download, which could look as if the study was saved. A click on Save that takes the
  focus from a changed field gets this page too: the field's post no longer reloads the page
  before Save leaves.

- On Textual with Python 3.9, an app starts after a program has called `asyncio.run`. Before,
  it stopped at the start with "There is no current event loop in thread 'MainThread'".

- On Qt, a `CheckListView` is only as tall as its rows. Before, in a sidebar, a page or a window
  with height to spare, it took that height and showed it as gaps above and below its rows.

- On the web, a chart's zoom shows the x range that the user selected. Before, the range grew
  to each vertical reference line out of it, so the user couldn't zoom into a part of the chart
  without its lines.

- On Textual, a radio group doesn't emit `value_changed` any more when code sets its `value`,
  nor for its first value as it shows. It reports the user's picks only, as on Qt and the web.

- An app that exits while a job writes to a SQLite model doesn't crash any more. The exit
  waits up to 5 s for the write, then interrupts it, and closes each database that no thread
  uses. A job that asks for a database once the exit started waits for the process's end. A
  web server that stops waits in the same way for the writes of the sessions that it closed.

- A crash or a kill doesn't leave temporary files for good any more. Each process keeps them in a
  folder of its own, in `composeui-scratch-<uid>` (`composeui-scratch` on Windows) in the system's
  temporary folder. An app's start removes the folders of the processes that ended: SQLite scratch
  databases, uploads, idle web sessions, a study's temporary files, and the unfinished file of a
  save or a download beside the user's file. Two saves of one study at once no longer share their
  unfinished file.

- A callback connected with `Application.connect` gets the app's own `main_view`, and a
  `ModelApplication`'s own `model`, from a signal of another app or a standalone signal:
  before, it got the other app's, or raised `ValueError`. A callback's default for
  `main_view` is used when a signal has none, as it is for `view` and `model`.

- A web session with a `session_ttl` longer than 14 days ends after `session_ttl` without a
  request, up to the 400 days that a browser keeps a cookie: before, its cookie lasted 14 days,
  and the session ended with it.

- A job waiting for a `@shared_data` load gets the load's last progress, also when the load
  ends while the job reports the progress before it.

- A job always ends. A job whose work calls `sys.exit` ends as one with a programming error
  does, and its task can start again: before, it stayed running. A job whose thread can't
  start leaves nothing running, and `Task.start_latest` keeps the run before it. A `finished`
  or `failed` callback that raises no longer stops `running_changed` from reporting the end.

- The translation check's `--write` writes the catalog beside it, then puts it in its place.
  Before, a write that failed, for example on text that UTF-8 can't encode, left the catalog
  empty, and the translations in it were lost.

- The translation check reads the app's modules that its views import, not only the modules
  of its views: those of the main view's package, or those beside a main view outside a
  package, such as `app.py`. Before, text made with `T` in another module, such as an
  error's message, was reported as unused when translated, and was not reported or added by
  `--write` when missing. An app's check can now report this text as missing.

- Opening a study saved during a run enables the views of `Task.disables` and disables the
  controls of `Task.cancel_with`, as Open drops the run. Before, they kept their state in the
  saved study: the fields stayed disabled and Stop enabled, with no run going on.
- On the web, an uploaded file whose name, once cut to its length limit, starts with a dot,
  or that names a Windows device, such as `NUL.csv`, is kept under a name that starts with
  `upload-`. Before, the first was a hidden file, which the lists of the server's files leave
  out, and Windows lost the second.
- `View.refusing` and `OkCancelDialogView.refusing` tell mypy that they catch the refusal.
  mypy no longer reports the code after the `with` block as unreachable.
- A `LabelView` wraps a long line to the width of its page on every backend, and breaks a
  word longer than a line, such as a path. Before, a long line on Qt and Textual, and a long
  word on the web, widened the page, which scrolled sideways and hid the end of the text. On
  Qt, a window with a long label can now open narrower, down to `MainView.minimum_width`
  (720 px by default), with the label wrapped. Set `minimum_width` to open it wider.
- A `HorizontalView` whose views take no share of its width, such as a row of buttons, puts
  the views that don't fit on the next line, on every backend. Each view keeps its own width,
  and `align` packs each line at the row's start or end. A view is at most as wide as the
  row, so a long label in it wraps. Such a row also wraps with a share of 0 beside a view
  that takes the rest, such as a title. Before, such a row widened the page
  on the web: on a phone, the page scrolled sideways, and a row packed at its end hid its first
  buttons. Textual cut off the buttons past the terminal's width, and Qt squeezed them, which
  cut their text. In a Textual form dialog, such a row was also packed at its end, whatever
  its `align`.
- A text field's `text_changed` and `text_edited` report the user's changes only, on every
  backend. On Textual, text or a value that code set in a text, number, date or path field
  emitted both, as if the user had typed it. On Qt, a date set by code emitted
  `text_changed`. A path or a date that the user picks emits `text_changed` only, now on
  every backend: Textual emitted `text_edited` too, and a date picked on the web emitted
  neither.
- A table that overrides `cell_widget(row, column)` gets a widget per row on every backend.
  Qt and Textual drew no "…" button for a widget that `cell_widgets` didn't declare, and
  Space on Textual didn't toggle such a check box. On the web, its list of the server's
  files didn't open, and an upload to its cell could be deleted after the next upload.
- On the web, sorting a table without a filter bar no longer sends a count of its rows that
  the page has no place for. The browser logged an `htmx:oobErrorNoTarget` error each time.
- On Qt, a page taller than the window scrolls, as on Textual and the web. Before, Qt
  squeezed its views: an expanded `ExpanderView` cut its lines, and a table in it could shrink
  to one row. A page wider than the window scrolls sideways. A page in a `Router` also fills
  the window's height now. A view that scrolls within itself, such as a `MarkdownView`,
  reaches the bottom of the window.
- On Qt, a `VerticalView` is as tall as its views, in a page, a tab, a sidebar or right in
  the window. Before, it took a share of the spare height, and a large gap showed under its
  views. A `VerticalView` that holds a view that scrolls within itself, such as a
  `MarkdownView`, gives that view all its spare height while it shows: in a page, the view
  reaches the bottom of the window, also when it shows only after the page was built.
- On the web with `--reload`, a program that the app starts no longer inherits the key that
  signs the session cookies. A program that showed its environment to a user, for example in a
  `ConsoleView`, showed the key.
- On Qt and Textual, setting `StatusBar.timeout` once the window is shown no longer raises
  `MissingRefreshAttributeFunctionError`. The next message takes the new timeout.
- On Qt, Textual and the web, calling `LogView.set_validator` once shown no longer raises
  `MissingRefreshAttributeFunctionError`.

## [0.4.0] - 2026-11-19

### Added

- `--log-reactivity` shows how many reactions watch a changed input. For each run, it logs
  the causes and the time spent in the method. `--debug` also enables this trace.
- Layers in a chart: a `ChartView` draws lines, dots and bars over the same axes, for example
  a line over bars. The bars of several series stand side by side at each x, and the lines
  and dots are over them, on Qt, Textual, the web and in report images.
- Stacked bars: `ChartView.bar_mode = BarMode.STACKED` places the bars at an x on top of
  each other, the values over 0 up and those under 0 down, a stack per y axis. The hovered
  values stay each series' own. On Qt, Textual, the web and in report images.
- Dates on a chart's x axis: `Axis(scale=Scale.TIME)` shows the x as dates and times, in UTC,
  as written. A series' x, a vertical reference line and an axis' bounds take `datetime.date`
  and `datetime.datetime` values, held as seconds since 1970. The hovered values show as
  precisely as the data. On Qt, Textual, the web and in report images.
- Axis bounds: `Axis(minimum=..., maximum=...)` sets the ends of a chart's axis, one or both,
  for example `Axis("Load", unit="kN", minimum=0)`. The other end fits the data. The user can
  still zoom past them on Qt and the web. On Qt, Textual, the web and in report images.
- A second y axis in a chart: `ChartView.y2` is an `Axis` at the right, with its own unit and
  scale. A series or a horizontal reference line with `on_y2=True` is on it, for example a
  revenue over the units sold. It shows only when something is on it, on Qt, Textual, the web
  and in report images.
- Bars without categories: `Series.bars(name, values, x=...)` puts a bar at each x of a
  numeric axis, as wide as its share of the smallest step between two x.
- `MetricView.delta_format` sets the number format of its change badge on Qt, Textual and
  the web, for example `".1f"` for one decimal place. Its default keeps the existing format.
  Formats are limited to 64 characters, with width and precision at most 1,000, to prevent
  excessive memory use when opening a study.
- Autosave on Qt and Textual: a main view with `autosave = True` saves the unsaved work to a
  folder of the app's own in the user's data directory, every `autosave_interval` seconds (60
  by default), in a thread, and logs it. After a crash, the next start asks whether to restore
  it, with its changes unsaved, or discard it; closing the question keeps it for the next
  start. Save, New and Open delete it, and a clean close deletes the folder. The folder is
  named after the main view's class, and a script's file; `app_id` gives it a fixed name.
  `COMPOSEUI_AUTOSAVE_DIR` names another directory.
- New, Open and Exit ask before they lose the study's unsaved changes, with Discard and Cancel:
  on Qt when the window closes too, on Textual on Ctrl+Q, and on the web after Open uploads the
  file. Every app with a File menu asks, with no change to its code. A change is what Save
  would write differently, the model's data included.
  `MainView.has_unsaved_changes()` tells whether the study has changes, and
  `ask_discard_changes(proceed)` asks before an app's own action replaces the study. What the app
  does on its own as the study starts, the jobs it starts then included, is not a change.
  `Model.data_version` tells a model's changes; `SqliteModel` counts its committed writes, but
  not those of these jobs. A reload and an idle web session keep the changes unsaved.
- `@shared_data`, in `composeui.core.shared`, loads data once per process for every session, such
  as a dashboard's CSV file. The jobs that ask meanwhile wait for the one load and get its
  progress. Each session gets a copy that its changes can't spread from: a clone of a Polars
  frame, a pandas frame with copy-on-write, or a read-only NumPy array. A value that a session
  could change is refused. The Uber dashboard examples read their CSV file once.
- `JobCanceledError` stops a canceled job without a result. Its job fails with it, logged as
  information, without a traceback.
- `Signal.connect` injects the signal's owning view into a callback's `view` parameter,
  also before an app is built. `Application.connect(view=...)` keeps its explicit view.
  A view refuses a signal that another view owns.
- `CheckListView` and `MultiComboBoxView` pick several of their `values`, on Qt, Textual and the
  web, with their form rows. A check-all box checks the choices shown, and an optional search
  shows only the choices whose label holds its text. A study saves the choice.
- `RangeSliderView` and `FloatRangeSliderView` pick a range with two handles, which stop on each
  other, and `DateRangeInputView` a range of dates, in two date fields, on Qt, Textual and the
  web, with their form rows. An end set past the other moves the other to it.
- Dashboard helpers, in `composeui.core.dashboard`, for any frame that Narwhals reads:
  `column_filter` binds a choice, a range slider or a date range to a column, `fill_filters` gives
  the filters their column's values, and `filtered` keeps the rows that they accept.
  `counts_of` counts the rows per category for a bar chart, and `show_frame` shows a frame in a
  large table. `read_frame` reads a user's CSV or Parquet file, and refuses a compressed CSV file
  or one of too many columns. `frame_content` gives a frame's rows to a `DownloadView` as CSV or
  Parquet. A tutorial, "Dashboards from a dataframe", and a first dashboard example
  (`uberdashboard.py`) show them.
- The documentation site offers two versions: current `main` and the latest release tag.
- `WebApplication.session_idle` saves a web session idle for that many seconds to disk and frees
  its memory. Its next request opens it again, and its page reloads. A session stays in memory
  while it holds what it can't save, for example while a job runs, and while
  `MainView.can_hibernate` returns False. At most `max_saved_sessions` are on disk.
- A reload, and an idle web session, keep the tab shown, the sizes of the panes, and whether the
  sidebar is retracted. A field of an app's views tagged `SESSION` is kept too.
- `DownloadView` gives the user a file that the app makes on a click, on Qt, Textual and the web.
  `MainView.download` gives one from the app's code, for example after a job. The web downloads
  the file in the browser. Qt and Textual ask where to save it. With `in_job`, the file is made in
  a job, and the button is disabled meanwhile. Without a backend, as in a test,
  `MainView.downloads` keeps the files given.
- A `DownloadView`'s `content`, and `MainView.download`, can give a `StreamContent`: its `write`
  function writes a large file as the user receives it, without a copy in memory or on the disk.
  The web runs it once, when the browser fetches the file, and slows it down to the browser's
  pace. Qt and Textual run it in a job, after the save dialog. At most
  `WebApplication.max_download_streams` files are written at once on the web, and
  `max_session_download_streams` for one session.
- `WebApplication.shutdown_timeout`, 5 seconds by default, is how long a web server that stops,
  or restarts with `--reload`, waits for the requests in progress, such as a large download.
  Past it, it ends them. Before, it waited for them all.
- `View.build_task(work)` builds a task in any view, such as a panel or a list's row, without the
  main view. The main view's jobs run it. When a `ListView` removes a row, the run of the row's
  task is canceled, and its outcome reaches no view.
- `WebApplication.filter_patterns = False`, or the `COMPOSEUI_FILTER_PATTERNS` environment variable
  set to `off`, refuses the regular expressions of table filters. A crafted one can stop a deployed
  web app for a long time.
- `get_logger` gives an app a logger that writes as ComposeUI does and follows `--log` and
  `--debug`.
- `DimensionShape` shows a measurement in a `DrawingView`: a line with a tick at each end and a
  label, on Qt, Textual and the web. The ticks keep their size at any scale.
- `fill_color` on `Series`, `PolygonShape` and `CircleShape` gives a filled area a color other than
  its line's, on Qt, Textual and the web, and in a chart's image.
- `DrawingView` shows a diagram of lines, polygons, circles, arrows, and text on Qt,
  Textual, and the web, without an image. A new `shapes` list redraws it. The text and the arrow
  heads keep their size at any scale. A line has a `LineWeight`, and a text a `TextRole`.
- `is_filled` on `SliderView` and `FloatSliderView` turns off the accent color on the track up to
  the handle, on Qt, Textual and the web.
- `FloatSliderView`, with `RowFloatSliderView` and `LabelRowFloatSliderView`, picks a decimal
  number by dragging a handle on Qt, Textual and the web. Its steps are exact: three steps of `0.1`
  give `0.3`.
- `LabelView.role` (`TextRole`) says what a text is: a title, a subtitle, a caption, muted text,
  an error, a warning or a success. Each backend shows the role in its own way, and on the web a
  title and a subtitle are real headings.
- `grid_cell` declares a view field of a `GridView` on one line: its cell, its view, and the view's
  fields, such as `grid_cell((1, 0), ButtonView, text="Add")`.
- `ImageView` shows an image on Qt and the web: a file, bytes, or a Matplotlib figure
  (`show_figure`). The new `figureviewer` example redraws a figure as a slider moves. Textual shows
  its description, or the image with the `terminal-images` extra, on Python 3.12 or later, in a
  terminal that supports Sixel or Kitty graphics.
- `AllowedUrls` limits the URLs that `fill_from_url` and `open_csv_url` take from a user: the hosts,
  the schemes, and the redirects. They refuse any other URL before its request.
- `fill_from_frame`, from `composeui.core.dataframesource`, imports the rows of a dataframe into a
  `CSVSqliteTable`, such as a Parquet file that the app read with Polars or pandas. It works as
  `fill` does, with progress, rollback and the row class's checks, and it needs the `dataframe`
  extra. `CSVSqliteTable.fill_rows` imports rows from any iterable of dictionaries.
- `FileUploadView`, with `RowFileUploadView` and `LabelRowFileUploadView`, lets the user give the
  app a file on Qt, Textual and the web. Its `uploaded` signal gives an `UploadedFile`: the file's
  name, size, type and path. On the web, each session keeps its own copy until the view's next
  upload or `clear()`, once its jobs are over, or the end of the session. On Qt and Textual, the
  path is the user's own file.
- `MainView.min_free_disk` sets what uploads leave free on the disk, 1 GiB by default. Below it, the
  server stops writing the file, and the status bar says that it has no room. A full disk gives the
  same message.
- `MainView.max_upload_size` sets the largest file that a user can upload to the web app. It is
  5 MiB by default. The server refuses an upload's body of more than this size plus 1 MiB. A file
  over the limit stays in the browser, and the status bar says why. Before, a file far over the
  limit failed without a message. An upload goes to a file as it arrives, and the server moves this
  file, so a large upload takes no memory and no second copy, and doesn't block the session.
- The `composeui run app.py` command starts an app from a Python file, and reloads it on a change.
  A file that defines one `MainView` class needs no `run` call. A file with a model calls `run`
  with its model. The options after the file, such as `--backend qt`, go to the app. The
  `--no-reload` option goes before the file.
- Reactive methods: `@reactive`, from `composeui.core.reactivity`, marks a view method that
  ComposeUI runs again each time a view field that it read changes. The application runs it
  once at start-up. One event, such as the callbacks of one signal, runs each method once,
  in a fixed order. A method that sets a field that it reads raises `ReactiveLoopError`.
  `reactive_inputs(view)` lists what each method read in its last run.
  Once a reactive method exists, a write of a view field costs about one Python call more, and
  views build as fast as without one.
- `Task.start_latest(*args)` starts a run that replaces the run going on, for an input that
  changes quickly, such as a slider. It waits `debounce` seconds first (0.2 by default, or
  `jobs.task(work, debounce=...)`), and the result of a replaced run never shows.
- `CSVSqliteTable.indexes` holds the SQL script that creates a CSV table's indexes. Before, a
  `create` set in the table's class was lost without an error, so a CSV table had no direct
  way to declare an index.

### Changed

- **Breaking:** each series of a chart has its own kind, and a `ChartView` has no `kind`.
  Make a series with `Series.line(name, x, y)`, `Series.scatter(name, x, y)` or
  `Series.bars(name, values)`: `Series(...)` now needs its `kind`, and takes its options by
  name. Give a chart of bars its `categories` and `Series.bars` series, without
  `kind=ChartKind.BAR`. `ChartView.kind_of` and `ChartView.bar_slot` are gone
  (`ChartView.bar_slots` gives each bar series' slot). A study saved before opens with each
  series as its chart drew it.
- **Breaking:** the axes of a `ChartView` are `Axis` objects. `x=Axis("Time", unit="s")` and
  `y=Axis(scale=Scale.LOG)` replace `x_title`, `x_unit`, `x_log`, `y_title`, `y_unit` and
  `y_log`, and `Axis.label` replaces `ChartView.axis_label`. To change an axis, set a new one:
  `chart.y = attrs.evolve(chart.y, scale=Scale.LOG)`. `bar_chart` takes `x=` and `y=` axes
  instead of `x_title=` and `y_title=`. A study no longer saves an axis' unit and scale: they
  belong to the app's code, as its title does.
- A signal's callback with a parameter named `view` gets the view that owns the signal, as one
  named `main_view` or `model` gets the app's. Before, it got one of the signal's arguments.
  Without an owning view, the call raises `ValueError` unless the parameter has a default.
  Rename the parameter to keep the argument.
- ComposeUI installs narwhals, so `DataFrameSource`, `series_of`, `points_of` and
  `fill_from_frame` need no extra. The `dataframe` extra installs nothing more, and goes in a
  later release.
- A slider refuses a range of more than 2,147,483,647 steps with `ValueError`. Qt raised
  `OverflowError` as it showed one.
- The web sends the files of `MainView.download` as they are, not compressed. Compressing a large
  file took the server's event loop, which every session shares, for its whole transfer.
- The web builds the views of a page or a tab the first time it shows, as Qt does. A session of
  an app with many pages or tabs takes less memory, and its first page comes sooner: with 20 pages
  of 60 widgets, 518 KiB instead of 924 KiB, and 43 ms instead of 61 ms on the server.
  Until then, the views of the page or tab have no web renderer (`renderer` is `None`).
- The renderers of each backend moved to a module per family in its private `_renderers`
  package, and the views to `composeui.core._views`. `composeui.core.view` still exports every
  view. Each backend's `renderers` module maps the views' keys to the renderers, so an app that
  imported a renderer from `webrenderer`, `qtrenderer` or `textualrenderer` imports it from
  `renderers` (for example `composeui.webcore.renderers.WebButtonRenderer`). Import
  `RendererType` from `composeui.core.registry`, not from `composeui.core.view`.
- A view makes each of its signals the first time the app's code or a backend reads it, so the
  signals that nothing connects cost no memory. On the web, a session of an app with 20 pages of
  60 widgets takes 390 KiB instead of 518 KiB on Python 3.9, and 284 KiB instead of 411 KiB on
  Python 3.12. `repr(view)` no longer lists the signals.
- `CheckBoxMixin.shows` and `Task.show_state` follow their inputs as reactive methods of the
  view that they change. In a signal's callbacks, the views that they show or hide change
  once the callbacks are done, with the reactive methods, not at once. `reactive_inputs`
  lists them as `shows` and `show_state`. An app that uses them records the reads of its
  view fields, as an app with a reactive method does.
- A list that a view holds, such as a map's `points` or a table's `rows`, can't change in
  place: `append`, `pop`, `x[i] = ...` and the like raise a `TypeError` that names the
  attribute. Such a change reached no renderer, so the screen kept the old list. Set a new
  list instead: `view.points = [*view.points, point]`, or `view.points += [point]`.
- A view and its renderers take less memory, on each backend. On the web, a session of the
  example apps takes about 40% less, and a session of an app with 4,000 widgets takes 3.5 MiB
  instead of 8 MiB. Signals share what they hold until
  a callback connects, and renderers of the same kind share their handlers. A signal builds its
  log message only when signal logging is on (`--log-signals`).
- A `SourceTableView` whose job orders the rows finds the selected rows that the new order shows
  in the job too. On Qt and Textual, when rows are selected, the window no longer stops for a pass
  over every row once the order is there: 0.3 s with 10 million rows. Only the rows selected while
  the job ran are looked for after it.
- `SqliteSource.ordered_ids` reads the ids in batches, into an `array` while they are integers.
  A large table orders a million rows with a peak of 9.5 MiB of Python memory instead of 42 MiB.
  The result is no longer a `list`: compare `list(source.ordered_ids(...))` with a list.
- A `SqliteSource` sorted without a search or a filter first asks SQLite whether the column has an
  empty cell. Without one, a single query orders the rows: 10 million rows sorted by an indexed
  number take 3.4 s instead of 5.2 s. A column with empty cells takes the same time as before. So
  does a source whose query SQLite would compute again to answer, such as a `GROUP BY`: past a
  small amount of work, SQLite stops the question, and the sort reads the empty cells apart.

### Fixed

- On Qt and Textual, a metric shows a NumPy number as its change, e.g. a `numpy.float64` read
  from a pandas column, instead of failing.
- Textual draws a chart whose axis has no value to show, instead of failing: an empty chart
  with a log axis, a log y axis with only vertical lines or with all its series on `y2`, and a
  series of gaps alone, such as one whose values a log axis can't show. Such a series isn't
  drawn, nor named in the legend.
- On the web, a page keeps its session when the server's clock steps back, e.g. at a time sync.
  The session cookie was refused until the clock caught up: the page reloaded into a new
  session, without the unsaved work.
- The documentation sitemaps omit the search pages, which tell search engines not to index them.
- The stable documentation includes the GitHub link's stylesheet, which keeps its icon small.
- On Qt and Textual, Save writes into the study's file, and asks for one only when the study
  has none; Save As asks. Save asked for a file each time. Save asks before it replaces a file
  that changed on disk since it was opened or saved.
- On Qt, a dialog that the app opens before its window is built, e.g. from a callback of
  `loaded` at the start, shows over the window. It stayed hidden.
- On the web, updates to console text and lists no longer raise a JavaScript error while a
  control has focus.
- On Textual, a slider and a range slider no longer report a drag's value twice on a slow
  machine. The handle's rest and the release could both report it, when the release came as the
  rest's report was on its way.
- On Qt, an empty date input's calendar opens on the month nearest to today's that its `minimum`
  and `maximum` allow. It opened on today's month, whose days the user couldn't pick when today
  was out of the range.
- On Qt and Textual, a slider and a range slider report a drag once the handle rests for 150 ms,
  and on release, as the web does. They reported each step, and the app's work on each, such as
  a dashboard drawn again, made the handle lag behind the mouse.
- On Qt, a date picked in a date input's calendar shows in the field at once. It showed only
  once the app's work on the new date was over, such as a dashboard filtering its rows.
- On the web, a click on a table's check-all box does what the page shows. Before, when the app
  had checked every row and the page still showed the box unchecked, the click unchecked them
  all.
- On Qt, a date input's calendar offers its new `minimum` or `maximum` at once. It offered the
  previous one, until the next change.
- A web session no longer expires during a request that outlasts `session_ttl`, such as a large
  upload or download. It is idle from the request's end.
- On the web, a tab left open on a page of an ended session reloads when the user acts on it, also
  after another tab opened the app. The session ended when the server restarted, or when it
  expired. The tab's posts failed with `404 Unknown widget` before, and Save downloaded the other
  tab's study.
- A selection that a study restored stays when rows replace a source without rows, such as an empty
  `DataFrameSource` built before the data is loaded.
- `selection_changed` emits `[]` for rows that replace a selection of positions once they are
  ordered, also when a job orders them. A callback read the old order before.
- New `records` in a `ListSource` without an `id_field` clear a table's selection, as new rows in a
  `DataFrameSource` do, and `selection_changed` emits `[]`. The selection moved silently to the
  records now at those positions. A source of your own can do the same with `row_ids_scope`.
- A study opens without a filter that a `SourceTableView`'s source no longer takes, as it does on
  other tables. It raised an error before.
- A study saves and opens a record's `timedelta` field, as the text a cell shows. Saving one failed.
- A column of lists in a Polars or PyArrow frame no longer makes a large table's search fail. The
  search passes over it, and a filter or a sort on it does nothing.
- A new `frame` of a `DataFrameSource` whose columns have other types no longer makes a table's
  filter fail. A new frame without one of the source's columns is refused with a `ValueError`.
- A pandas column of `Decimal` values sorts and filters as numbers in a large table, as with Polars
  and PyArrow.
- New rows in a `DataFrameSource` without an `id_column` clear a table's selection, and
  `selection_changed` emits `[]`. The selection moved silently to the rows now at those positions.
- A duration column of a large table sorts by length, filters by a length such as `>1d 2h` or a
  number of seconds, and shows as `1d 2h 30m`, with each dataframe library. With Polars, such a
  column made any search of the table fail. A table of records edits a duration in the same format.
- A date filter on a dataframe's column with a time zone no longer fails. A date without a zone
  is the time in the column's zone, and a date with a zone is an instant.
- An empty cell of a pandas text or category column no longer matches a search or a filter for
  "none" or "nan" in a large table, and it sorts with the other empty cells.
- A log message no longer draws over a Textual app: from the start of the app, the messages go to
  `composeui.log`, or the file of `--log-file`, and the app shows the path when it exits.
- `--reload` shows a value changed in the code, such as the `shapes` of a `DrawingView`, instead of
  the value saved by the previous run. The other values stay as the user left them.
- `--reload` runs the changed code on every change of an app started as a script
  (`python app.py --reload`). Before, the second change failed, and the window kept the old code.
- A study whose archive holds a member's name that can't be decoded is refused as invalid. Before,
  opening it raised an uncaught error.
- A study keeps a date's UTC offset of less than a second on Python versions that read it as UTC.
- On Qt, a refresh that raises no longer leaves the widget's signals blocked, which cut the user's
  later edits off from the view. A widget blocked before a refresh stays blocked.
- A failed JSON save or a canceled CSV export keeps the previous file, and a canceled export no
  longer reports success. Before, the failure or the cancel destroyed it.
- A study whose archive marks a member as patched data or as strongly encrypted is refused as an
  invalid file. Before, opening it raised `NotImplementedError`, and the web answered with a server
  error.
- On Qt and Textual, setting a radio group's value to `None` clears its selection, as the view holds
  no choice.
- On Textual, a job that reports progress inside a SQLite transaction no longer deadlocks when its
  callback reads the same model: a job's results are delivered without waiting for them.
- On the web, an upload whose name has only letters outside ASCII before its extension, such as
  `データ.csv`, is no longer refused for its type.
- Chart image exports that overlap, such as two web sessions saving a chart at once, no longer
  corrupt Matplotlib's global settings. Each export keeps its own, one at a time.
- A closed web session no longer runs the callbacks of its jobs, whose progress or outcome arrives
  after the close.
- A CSV row without a value for a required field, such as a short row, is refused. Before, a text
  field stored the text "None", and a boolean field stored false.
- Check-all and a Textual row edit of several cells stay on their records when a `cell_edited`
  callback sorts, replaces or removes the rows. Before, the next edit could land on another record.
- A web session whose setup fails closes the model it built. Before, each failed request leaked one
  model's resources.
- On the web, an upload refused because its file path field is disabled no longer deletes the copy
  that the field holds.
- `DataFrameSource` with an `id_column` keeps the frame's order for rows with equal cells, as
  `ordered_ids` promises. Before, it ordered them by ID.
- A disabled or hidden web control refuses the events of a stale or crafted post, as a button does,
  and a disabled tab can't be selected.
- On the web, a session that ends while a job writes to its `SqliteModel`, such as a session that
  expires during a long import, no longer crashes the server. `SqliteModel.close` closed the
  connection during the job's statement, which could end the process and every session in it.
  `close` still returns at once: the connection now closes when the write's transaction ends. The
  end of a session also cancels its jobs.
- Imports into a `CSVSqliteTable` slow down much less when several run at once, such as the loads
  of several web sessions. An import wrote one statement per row, and Python's `sqlite3` gave the
  GIL to another thread at each one. It now writes many rows per statement. In the SQLite Uber
  pickups example on the web, 4 sessions at once load in 35.5 s, down from 200 s. One session
  takes 9.0 s.
- `fill_from_frame` checks the columns in the frame's library, not each row in Python. A Polars
  frame of 300,000 rows, with the Uber pickups example's row class, imports about 3 times as
  fast. A row class with its own code, such as a converter, still has each row checked in Python.
  Both ways refuse the same rows, with the same messages.
- `CSVSqliteTable` imports a CSV file about twice as fast when dates repeat in it. The 1,028,136
  rows of the Uber pickups example take about 10 s, down from about 20 s, with the same checks on
  each row. An import holds more memory for its dates, about 5 MiB for this file, and frees it
  at its end.
- The web server answers a post sent twice with nothing: it no longer repeats its effects, or lets
  later posts run before the original ends.
- On Textual, the date field's calendar opens on the first and last valid dates, and its keys stop
  there. Before, it crashed on December 9999.
- In the SQLite Uber pickups example, moving the hour takes about 0.3 to 0.4 s on the web, down
  from about 1.7 s, and sorting its table about 70 ms, down from about 860 ms. An index on the
  hour replaces a scan of every row. A study saved before the index opens through a migration.
- When Qt reloads in place and the state can't be saved, the window keeps the previous code, and
  later changes still reload. Before, the reload stopped for good.
- On Qt, closing a page of many widgets no longer freezes the app for seconds. Freeing a
  page of 1,000 rows took about 1.6 s, and four times as long for twice the rows. It now takes
  about 0.2 s, and about twice as long for twice the rows. A widget's Qt connections now hold
  its views weakly, as on Textual and the web: an open window no longer keeps alive the views
  that the app dropped.
- On Textual, a callback handed to the app's thread runs once when it raises `RuntimeError`. Before,
  it ran a second time, on the worker's thread.
- A web session restored by `--reload` owns its uploads, and deletes them when it closes or expires.
  Before, they stayed on the disk.
- On the web, a job's `finished` callback can start another job or task. It raised
  `CalledInJobError`: the web hands a job's outcome over in the job's thread, which took the
  callback for the job's own function.
- A `DataFrameSource` sorted by a text column keeps its empty cells, "" and missing ones
  alike, in the frame's order, as `ListSource` and `SqliteSource` do. Before, "" came first.
- A job dropped by New or Open can't write into the study that replaced its own, and a web session's
  uploads stay until every worker that may read them has ended.
- On Textual, a form or message dialog that the app closes while another dialog covers it no longer
  comes back as a modal that Escape can't remove.
- On the web, a download whose `export_filename` holds a control character no longer fails:
  the server refused its header. A quote, a backslash or a "/" in the name no longer goes
  into the header as it is. It broke the name that the browser shows.
- On the web, a chart, map or calendar whose library failed to load asks for it again on the page's
  next change, without a full reload.
- Opening a damaged study no longer fails with an error that the app doesn't catch. Its
  archive may place its directory or its files before the file's start, or ask for a newer
  zip version. The app now refuses such a study as any invalid one: "it isn't a valid ...
  file".
- On Textual, the shortcut of a disabled action does nothing. Before, it still ran the action, such
  as a disabled New.
- On the web, an answer that arrives late no longer overwrites a fragment that a newer answer
  already showed.
- On the web, a click on a chart whose pointer moves a little, up to 3 pixels, is a click
  again: `clicked` emits it. uPlot took any move for a drag. It lost the click, and zoomed
  the chart into the pixels that the pointer moved across.
- A `RecordTableView` edits a field of `decimal.Decimal`, or of an enum of numbers. The
  table refused every edit of such a cell, even of the text that the cell showed. An enum's
  cell now takes a member's value, as the cell shows it, and an enum that is also a `str`
  gets its member, not a plain `str`. A study saves a `Decimal` as its exact text: saving
  one failed.
- The timer of an old status message no longer clears a newer message when it was already firing.
- The catalog check finds a translation that drops or adds a `{}` value, or a value in a
  format such as `{count:{width}}`. It took each `{}` for the same one, and left out the
  values in a format. It no longer tells `{name.real}` and `{name}` apart: both format
  `name`.

## [0.3.0] - 2026-11-02

### Added

- `TextAreaView`, a field for several lines of text, and its form rows `RowTextAreaView`
  and `LabelRowTextAreaView`. The pipe form example has a comment in one.
- `base_folder` on file, folder and save path fields: the folder that a relative path starts
  from, rather than the process's working folder. `path` and the check of `server_roots` read
  the text from it, a picked path inside it shows relative to it, and the "…" button opens in
  it while the field is empty.
- `CellWidget.folder_path` and `CellWidget.save_path`, a folder's path and a path to save a
  file to in a table's cells, beside `CellWidget.file_path`. The three take `base_folder`.
- `CellWidget.path_by`, a path column whose widget is that of each row's kind, the text of
  another cell of the row: a file, a folder, or a file to save. When the user changes the
  kind, the widget follows. `TableMixin.cell_widget(row, column)` gets a cell's widget. The
  study inputs example (`studyinputs.py`) lists a study's files this way.
- `MainView.write_file(field, write)`, which asks before the app saves over a file that
  exists, such as a path typed in a save path field: it calls the app's `write` at once, or
  only once the user agrees to replace the file. When the user already agreed in the field's
  picker (`is_replace_agreed`), it doesn't ask again. The study inputs example saves a
  summary of its table this way.
- `DialogButtonView`, a button of a form or content dialog's own between Cancel and OK, such
  as Apply: it leaves the dialog open, or closes it with `closes=True`, and waits for the
  dialog's checks unless `checks=False`. `add_check` adds a check of the dialog's own, about
  any view it shows: its message stays in the dialog, and OK waits for it. `accepting` fires
  on OK while the dialog is still open, and a refusal in the dialog's `refusing` shows in
  the dialog and keeps it open. The base of the two dialogs is `OkCancelDialogView`. The
  pipe catalogue's Edit dialog has Apply, checks that no other pipe has the name, and shows
  why the database refuses a pipe.
- `OkCancelDialogView.show_message`, a message of information above a dialog's buttons, such
  as "Saved" after Apply: it doesn't stop OK, and goes on the next click, check or opening.
  The pipe catalogue's Apply says so in its dialog.

### Changed

- The web sends only the shown page of a `Router`. A change on another page waits until that
  page shows, so an app's other pages no longer add to each page load and response.
- The web sends only the shown tab of a `TabView`. Its views arrive when the user picks the
  tab.
- Qt builds a page of a `Router` the first time it shows, and the views of a tab of a
  `TabView` the first time the tab shows. An app with many pages or tabs starts as fast as
  one with a few. A page or a tab shows every change made before it was built. Its dialogs
  open from any page, and the title and state of a tab show on its tab at once. Until then,
  the views of the page or tab have no Qt widget (`renderer` is `None`).

## [0.2.0] - 2026-10-30

### Added

- `MainView.loaded`, a signal emitted once the views and the model's data are in place: as
  the app starts, with the study of `-f` or a new one, and after New and Open. An app gives
  again there what a study doesn't hold, such as the source of a large table, which a load
  left as it was.
- `composeui.core.dashboard`, for shorter dashboard code: `DashboardView`, a wide main view
  without the File menu, and `bar_chart`, a bar chart as a view field's default.
- `Task.show_state`, which shows a task's loading, progress, or error in a label, and other
  views only once the task has a result.
- `CheckBoxMixin.shows`, which shows other views only while the box is checked.
- `CellWidget.file_path`, a file path in each cell of a table's column: typed, or picked
  with a "…" button. Qt and Textual open their file dialogs, and the web uploads the file.
- `ContentDialogView`, a dialog holding any view with OK and Cancel, such as a table to pick
  a file from. The app enables OK with `is_accept_enabled`, and a subclass can keep the
  dialog open on OK by overriding `accept`.
- `FilePathInputMixin.server_roots`, the folders of the server whose files the web's "…"
  button lists, instead of uploading a copy. The field holds the path of the file on the
  server. A typed path outside the roots gives `path` `None` on the web. Qt and Textual open
  their dialogs in the first root.
- `SavePathInputView`, `RowSavePathInputView` and `LabelRowSavePathInputView`, the path of a
  file to save, typed or picked in a save dialog, the first extension added to a name that
  has none. The user agrees to replace a file that exists (`confirms_overwrite`). On the
  web, the path is typed, or picked in the server's folders with `server_roots`.
- `FolderPathInputView`, `RowFolderPathInputView` and `LabelRowFolderPathInputView`, a
  folder's path, typed or picked in a folder dialog. On the web, the path is typed, or picked
  among the server's folders with `server_roots`.
- `CellWidget.file_path(..., server_roots=...)`, a table's file path cells picked among the
  server's files, as a field's. On the web, a path typed outside the roots is refused: the
  cell keeps its text, and the status bar says why (`TableView.file_texts`).
- `TableView.row_activated`, which emits a row's index when the user opens it with a double
  click or Enter, as a large table's `row_activated` emits its id. A double click that edits
  a cell, or clicks its button or link, doesn't open the row.
- `ConsoleView`, plain text that the app adds to as it comes, such as a process's output:
  `append` adds text, "\r" starts a line again, and the view keeps the last `max_lines`
  lines. It scrolls to its end unless the user scrolled up. On the web, a change sends only
  the new lines.
- `current_backend()` and `renders(view_type)` in `composeui.core.application`: the views
  that the app builds know its backend, and whether it shows a kind of view, such as a
  `MapView`, which Textual doesn't show.
- `Task.disables` and `Task.cancel_with`: the views disabled while a task runs, and the
  buttons or actions that cancel its run, enabled only until it is asked to stop. They
  follow every start and outcome. `Task.is_canceled` tells a run asked to stop.
- A console saves its text to a file: a "Save output…" button on Qt, the key `s` on
  Textual, and a download link on the web. `ConsoleView.export_text(path)` writes it, and
  `export_filename` names the file at first.
- A console copies its whole text to the clipboard: a "Copy all" button on Qt and the web,
  and the key `c` on Textual.
- A console searches its text: a search field on Qt and the web, `/` on Textual. Its
  matches are highlighted, and a count says which one is current. New lines keep the
  current match. `find_in_lines` finds them as the search does.
- A console removes the escape sequences of a terminal, such as ANSI color codes, from its
  text. With `ConsoleView.ansi_colors`, it shows their colors and styles on every backend
  (`TextStyle`, `line_styles`). Before, their characters showed in the text.
- A large table (`SourceTableView`) opens a row on the web too: a double click or Enter
  emits its id with `row_activated`, as on Qt and Textual.

### Changed

- `Task.cancel` emits `changed` when it cancels a run, so a `changed` callback can show that
  the run is stopping. Called in a job's function, it raises `CalledInJobError`, as
  `Task.start` does: call it on the main thread.

### Fixed

- With reload on, an app that runs the changed code, then exits at once, is no longer started
  again now and then. When the app acknowledged the change and exited between two of the
  supervisor's looks, the supervisor took the exit for a request to run the code anew.
- On Textual, a file or folder picker loading a folder no longer fails now and then with a
  `KeyError` on a style of its list. textual-fspicker read the styles from its loading
  thread while Textual applied them again; they are read on the app's thread.
- A large table of a `DataFrameSource` whose `id_column` is also one of its columns shows its
  rows. Its cells failed to read on Polars.
- A choice whose value is `None`, such as `{"All regions": None, "North": "north"}`, shows
  as selected when `value` is `None`, and its study saves it as that choice. A combobox
  showed nothing selected instead, on each backend.
- A job started before the main view shows, such as by `setup_model`, gives its result once
  the view shows. A job over before then gave it to no backend: a quick load stayed on its
  "Loading..." text.
- A chart shows the hovered values of a series of whole numbers, such as counts, as
  integers: `45280`, not `4.528e+04`, and `12`, not `12.00`. Qt and the web showed 4
  significant digits for every series. A series with other values still shows 4.
- A form row in another view than a `FormView`, such as a `LabelRowSliderView` in a
  sidebar, shows its label, its field, and its message, as a form shows them. No backend
  showed it, and nothing said why.
- A `FormView` shows its other views, such as a table or a row of buttons, in their place
  between its rows, also in a form dialog. Every backend left them out, and nothing said
  why.
- With reload on, an app that runs the changed code, then exits by itself soon after, such
  as one closing its window, isn't started again in a new process. The supervisor took its
  exit for a request to run the code anew.
- On the web, a click right after typing in a field sees the value typed, and Save or
  Save As saves it. The field posts its value as the click takes the focus, and the server
  could handle the click first.

## [0.1.0] - 2026-10-27

The first release on PyPI.

### Added

- Views as typed `attrs` classes, signals, models, and a `run` function that starts the app
  on the backend that the command line chooses.
- Three backends: Qt (the `pyside6` extra), Textual (the `tui` extra), and the web
  (the `web` extra, the default).
- Layouts, a status bar, menus, toolbars, inputs, forms and their checks, pages, tabs,
  resizable panes, a sidebar, dialogs, tables, large tables, trees, Markdown, charts, and
  street maps (Qt and the web).
- The state of the views saved to a study file and loaded from it. The file holds the
  version of its format and the app's `state_version`, and `migrate_state` upgrades an
  older one.
- Threads, SQLite models, CSV imports, translations, and tests of an app that need no backend.
- A skill for coding agents that write a ComposeUI app.
- `composeui.__version__`, the version of the installed package.

[Unreleased]: https://github.com/ehmoussi/composeui/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/ehmoussi/composeui/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/ehmoussi/composeui/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/ehmoussi/composeui/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/ehmoussi/composeui/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/ehmoussi/composeui/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/ehmoussi/composeui/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/ehmoussi/composeui/releases/tag/v0.1.0
