# The mesh view on the web

A `MeshView` is the largest thing that the page draws: its surface can be megabytes. The
renderer (`WebMeshRenderer`) and `meshes.js` keep it out of the fragments, which
[Design of the web backend](web-backend.md#requests-and-updates) explains.

- **The core makes the surface.** `mesh_surfaces` in `core/_views/meshes.py` turns sets of
  cells into triangles, the faces' edges without the diagonals of split quads, and the line
  cells. It keeps the faces that one cell of the set has. To find them, it mixes each face's
  points in one number and sorts these numbers. The mix only puts equal faces side by side:
  their points are then compared, so the surface is exact whatever the mix. The renderer makes a
  part per shown group, then one for the other cells. On a mesh of 714,000 tetrahedra that Gmsh
  made, the whole takes 0.16 s, against 0.55 s with a sort of the faces by their points. The
  code calls `np.unique` on no array of this size: from NumPy 2.3 on, `np.unique` uses a hash
  table, and takes 20 times as long on 386,000 sorted integers as NumPy 2.0. A sort
  (`_sorted_once`) or a mark per point replaces it.
- **Qt draws the same faces.** `mesh_faces` gives them to `qmesh.py` with each quad whole: VTK draws
  the edges of its polygons, and would draw the diagonal between two triangles. The widget keeps
  its last surfaces (`_surfaces_of`), and gives them the values of another field, or of another
  deformation (`_put_values`). A new mesh that differs by its fields alone, such as the next step
  of a computation, keeps them too (`has_same_cells`).
- **One face at each place of a 2D cell.** A MED mesh holds its 3D cells and the 2D cells of their
  skin. Two faces of the same points flicker: the graphics card draws one or the other at each
  pixel. `own_places` keeps the 2D cell, so that a group of faces keeps its color.
  The surface keeps two cells per face, the 2D cell and the 3D cell under it. A field's value is
  the 3D cell's, or the 2D cell's where it is NaN (`first_values`). So the geometry doesn't
  depend on the field, and a change of field sends no surface. The other cells' part is apart:
  the groups' faces come forward of it (see "Depth offsets"). `_GEOMETRY_FORMAT` is in the
  geometry's version: raise it when the same mesh gives other surfaces, or when the body is
  written in another way, as a browser keeps the old ones.
- **The fragment holds the look, the route the geometry.** The element's `data-mesh` JSON holds
  the parts' colors in both themes, their opacity and edges, the view's own camera or the fit,
  and the geometry's version: a hash of the mesh's `digest`, `shown_groups` and
  `other_cells`. A change of edges, camera, title or height sends this JSON alone.
  `GET /_composeui/widget/{id}/mesh?version=...` gives the geometry, as `picture` gives an
  image: the session's lock guards the lookup and the read of the view, and the surface is
  made outside it, in the thread pool. Its address names its content, so the browser keeps it
  (`private`, `immutable`). Another kind of widget, or no session, answers 404. Any version but
  the one that the view shows answers 204, which the browser doesn't keep (`no-store`): see
  "Values that don't come".
- **Binary, not JSON.** The body is a JSON header's length and the header, then the points as
  little-endian float32, then each part's triangles, edges and
  segments as uint32, each on 4 bytes, written as the next point says. The
  renderer makes one geometry at a time, so a request that arrives while the geometry is made
  waits for it, such as the field's request that the page sends at the same time.
- **Differences between rows, for the gzip.** With the plain numbers of a mesh, the gzip of the
  answer shortens little, and takes half of the wait for a large surface. So `_packed` writes each
  array as the differences between a row and the one before, column after column: the first byte of
  every difference, then the second of every one, up to the fourth. A float counts as the integer
  of the same bits, and the differences wrap at 32 bits: `unpack` in `meshes.js` adds them up, and
  gets the same numbers, bit for bit. No value is rounded. The gain depends on how the mesh is
  numbered. A pipe of hexahedra whose surface has 415,000 triangles is compressed in 0.07 s
  instead of 0.32 s, to 0.1 MB instead of 4 MB. A mesh of 543,000 tetrahedra that Gmsh made is
  compressed in 0.09 s instead of 0.12 s, to 1.5 MB instead of 1.7 MB. The body stays compressed:
  without gzip, the pipe's 11 MB would arrive sooner on the same machine, but take 1 s at
  100 Mbit/s.
- **The body leaves the server, its places stay.** The body is most of what a session of a large
  mesh takes, and the browser keeps it. So the renderer keeps, by the geometry's version, only the
  places that a field, a deformation, a click and the text at the mouse need (`_Places`): the points
  used, and the cell of each triangle and segment, as uint32. Four rules say when the body goes
  (`_MeshResults`):
  - Once its route sent it. A browser that asks again, such as one that emptied its cache, makes
    the server find the surface again.
  - At the second field, or the second deformation, that the page asks for. A browser that has the
    geometry from another session never asks for it.
  - At a click, or at a text for the mouse: the page has drawn the geometry.
  - Never while the view shows a field on the cells' corners, which reads the body at each step.
- **One render window per widget, across swaps.** A swap of the fragment brings a new
  element: `meshes.js` moves the old element's canvas into it, applies the new JSON, and
  fetches the geometry only when its version changed. An answer for a version that the page
  no longer shows is dropped, also once the mesh is gone (`mesh=None`).
  When the widget leaves the page, the script deletes its render window and frees its WebGL
  context at once: a browser keeps about 16.
- **One whole image to the next.** The JSON of a new step comes without its values. Until the
  geometry, the field and the deformation that it names are all here, the page keeps the last image
  whole (`drawn`): its surfaces, its colors, its moved points, its title, its legend and its
  camera. The description, the height, the axes and whether the view is enabled are in the
  fragment, not in the image: they change at once. `show` then draws once. Values drawn as they
  come would show the mesh in its plain color and undeformed at each step, then the new colors on
  the old shape. The script keeps the old legend's element under the canvas, and hides the new one
  meanwhile. It writes the last image's title, from its JSON, in the new caption and in the
  element's `aria-label`. A change of theme and Save Image draw the last image again. The user can
  turn the mesh meanwhile: the image that comes then keeps their camera, not the JSON's. A field or
  a mesh that the app removes needs nothing: the page draws at once. `aria-busy` lasts until the
  page draws the JSON's image, or draws it without the values of a failed fetch.
- **One load per kind of values.** The geometry, the field and the deformation each have a
  `MeshLoad`: the version that the JSON names, and what came, or the request on its way. Another
  version empties it, so nothing that came for a step that the user left is drawn later. An
  answer counts only for the load's own request, not for its version: a user can leave a step and
  come back to it before the first answer.
- **Values that don't come.** A failed fetch ends the wait, and the page draws the view without the
  values. Without a field's, the mesh is in its plain color over the new legend: the last colors
  would pass for the new step's. Without a deformation's, the points are where the geometry has
  them, and without a geometry's, the last surfaces are in their plain color. An answer that can't
  be read, such as a geometry whose arrays don't end with its body, counts as a failed fetch: the
  script reads each one as it comes, before it changes anything of the image. Later changes of the
  page ask again, until five fetches failed. When a user goes fast through the steps, the server
  can show a later step than the one that the page asks for. The answer is then a 204, which the
  browser doesn't log as an error, and the page keeps its image: the view's new fragment is on its
  way. The page doesn't ask for this version again. Without a new fragment after a second, such as
  when another tab of the session changed the view, it asks for the fragment, and again while the
  request fails. After five times, it draws the view without the values. A page that changes more
  often than that, such as one whose console follows a log, doesn't start this second again.
- **A field apart from the geometry.** The core makes a field's positions on its scale, from 0 to 1
  (`field_coloring`): the magnitude or the component, the range, and NaN for no value. The JSON
  holds the scale's table (`mesh_table`): 256 colors, or a color per band. It also holds the field's
  version: a hash of the geometry's version, the digest of the field shown (`MeshField.digest`), the
  field's name, the component shown, the range, and what the scale places the values by, such as its
  spacing (`position_inputs`). A field's digest is made the first time it shows, so a mesh's other
  fields are never read. The mesh's `digest` leaves the fields out, so a change of field sends no
  surface. The meshes that `Mesh.with_fields` makes share one `_MeshShape`, which holds the points,
  the cells, the groups and their digest: the digest is made once for all the steps.
- **The field's route.** `GET /_composeui/widget/{id}/mesh-field?version=...` gives the
  positions as float32, one per point of the geometry, or one per triangle, then per segment,
  of each part, in the geometry's order. A field on the cells' corners gives 3 per triangle,
  then 2 per segment: each one's cell's value at its point, which `corner_numbers` finds. The
  geometry keeps where each part's triangles and segments are in its body, and reads them
  back (`_unpacked`), rather than keep them twice. The session's lock and the cache headers are
  those of the geometry's route. The renderer keeps the coloring, and picks the positions from it
  again at each request. A change of the scale's colors keeps the positions and their version.
- **The field on the page.** `meshes.js` fetches the positions when the field's version changes, and
  draws them with the rest of the image. The parts of the groups, or the whole mesh, map them
  through a lookup table, interpolated before the mapping, as on Qt. vtk.js makes a texture of this
  table, and centers its first and last texels on the ends of the range. So the script gives the
  range from the middle of the first texel to the middle of the last one: else the edges of the
  bands would move, to 25 % and 75 % for 3 bands. It repeats each color on many texels, because a
  GPU rounds a place to about 1/256 of a texel. The part of the other cells keeps its grey. For a
  field on the cells' corners, the script gives each colored part's faces and lines points of their
  own, a copy of the geometry's at each corner, moved with them by a deformation: two faces that
  share a point show their own values there. Qt does the same with its surface (`_own_corners` in
  `qmesh.py`). The edges keep the shared points. The script sets the positions on the actors again
  only when the geometry, the field, the scale's table or the theme changes: vtk.js sends them to
  the GPU again, and a swap such as a camera's answer changes none of them. The legend is HTML under
  the canvas, made by the same function as a `ColorLegendView`'s.
- **A deformation apart from the geometry and the field.** The core gives how far the field named
  by `deformation` moves each point (`mesh_displacement`), and the renderer keeps it at its mesh
  and field (`MeshDisplacements`). The JSON holds the scale and the deformation's version: a hash
  of the geometry's version and the digest of the field. The scale is not in the version.
  `GET /_composeui/widget/{id}/mesh-deformation?version=...` gives float32 x, y and z per point of
  the geometry, in its order, with the session's lock and the cache headers of the geometry's
  route. `meshes.js` keeps the geometry's points apart, and gives the parts the points moved by the
  displacement times the scale. It moves them again only when one of the two versions or the scale
  changes, so a swap such as a camera's answer moves nothing. The fit is of the points moved, which
  the server computes at each change of the scale: about 20 ms for a million points, and 45 ms for
  groups shown alone. With `undeformed`, the fit is of the points before the move too.
- **The mesh before its deformation, from what the page has.** `undeformed` changes the JSON alone:
  its shape, its opacity and its grey in both themes. `showUndeformed` in `meshes.js` makes actors
  of the geometry's own points and of the triangles, edges and segments of the parts of the groups,
  or of the whole mesh. It makes them again only for other surfaces or another
  shape, not for another scale or opacity. At a scale of 0, it hides them, so that an animation
  through 0 sends nothing to the GPU again. They have no depth offset, so the deformed mesh hides
  them where it didn't move. A click searches the parts only. Qt does the same with the surfaces
  that the widget keeps (`_Undeformed` in `qmesh.py`).
- **The user's camera.** `meshes.js` posts the camera once a move ends, after a pause
  (`camera` event). The server sets it inside `stop_refresh()` and emits `camera_changed`, so
  the page gets no fragment back. A camera in the JSON that differs from the one the script
  last set or moved is the app's: the script shows it and posts nothing. Until a move's post
  is answered, the server's camera is older than the user's: a swap in that time, such as of
  a new description, keeps the user's camera, which the post then sets. A disabled view drops
  the post, so its swaps show the server's camera. vtk.js's own keys
  (wireframe, reset) are off: they would change the view without the server knowing.
- **The fit, at the canvas's width.** For a camera of `None` or a `CameraPreset`, the JSON holds
  a fit (`MeshFit`) in place of a camera: the side, the focal point, and for each corner of the
  box of the cells drawn, how far it stands toward the camera and the distances past it that fit
  it in the width and the height. Only the distance depends on the canvas's width, which the
  server doesn't know, and which differs between two tabs of a session. `meshes.js` takes the
  largest of `toward + max(width / aspect, height)`, as `MeshFit.camera` does on Qt: the Python
  code does the geometry, the script one line. It fits again at each size that the
  `ResizeObserver` reports, until the user moves the camera: a drag stops it from its start, as a
  key does. The renderer keeps the last fit, by the mesh, the groups, `other_cells`, the
  preset, the displacement, its scale and whether `undeformed` draws the mesh before the move: the
  box of a large mesh's groups takes a while, and each change of the view draws the fragment
  again.
- **One lamp, as on Qt.** The JSON holds the faces' ambient share and the lamp's place
  (`MESH_AMBIENT`, `MESH_LIGHT_POSITION`). `meshes.js` removes the light on the camera that
  vtk.js made at its first draw, which lights the three sides of a box seen from the iso side
  alike, and adds one camera light. A light left beside it would add to the lamp: the tests
  compare each side's shade with the lamp's angle, on Qt and in the browser.
- **No antialiasing without a graphics card.** When the processor draws, antialiasing takes two
  thirds of the time of a frame: on a mesh of 415,000 triangles, 143 ms with it and 51 ms
  without. A WebGL context keeps the antialiasing that it is made with, and vtk.js makes its
  context as soon as its window is. So `meshes.js` gives vtk.js a constructor of its view
  (`registerViewConstructor`) that makes the context first, without antialiasing.
  - **How the page knows.** It reads the renderer's name from the context that checks for WebGL,
    such as SwiftShader or llvmpipe. `failIfMajorPerformanceCaveat` doesn't tell: Chromium and
    Firefox give a context that the processor draws all the same. A name that the browser hides,
    or that the script doesn't know, counts as a graphics card's, which keeps the antialiasing.
  - **Smooth at rest.** The canvas at rest has two pixels across per pixel of the page, which the
    browser shrinks. Such a frame takes about 20 ms more than one without smoothing, and still
    less than one with antialiasing. With the edges shown, it takes as long as one with
    antialiasing: vtk.js draws a line of two pixels as several lines. A HiDPI screen has these
    pixels already: the canvas keeps its size, and its edges their steps, which are smaller there.
    The script enlarges a canvas up to 16 million pixels (`MAX_PIXELS`), for its memory, and up to
    the size that WebGL allows: a very large canvas is smoothed less, or not at all.
  - **While a pointer holds the mesh.** The canvas has one pixel per device pixel (`held`), from
    the press to the release. It changes its size before vtk.js reads the press: vtk.js keeps the
    pointer's place in the canvas's pixels, and the mesh would jump. On the axes, the hold starts
    once the press is a drag: a click on a dot draws once.
  - **The end of the hold.** A swap that moves the canvas takes the pointer from it, and vtk.js
    then misses a release elsewhere on the page. So the script listens for the release on the
    page. `endHold` ends the hold and vtk.js's own drag together (`handlePointerCancel`), also
    when the view is disabled. A release outside of the page gives no event: the next move over
    the mesh without a button ends the hold.
- **A press that stays in place is no move.** vtk.js starts a move at the press, and turns the
  mesh at the first pixel. `meshes.js` keeps a press apart (`still`) until the pointer goes 3
  pixels away: it stops the pointer's moves before vtk.js hears them, and the camera stays the
  app's. The move starts at the third pixel, at a second button or finger, or at the wheel
  (`startMove`), and its end posts the camera. vtk.js tells the end of a wheel's move 0.2 s late,
  so this end can come during the next press: it still posts the zoom. On Qt, `VtkCanvas` keeps
  the press back in the same way, and VTK never hears of a click, but on its axes.
- **The page finds the face, the server names the cell.** A click in place, or Enter, makes
  `meshes.js` look for the face under the pointer (`hitAt`): a line from the camera through the
  pointer, against each triangle in turn. That takes 5 to 12 ms on 420,000 triangles, once per
  click, and needs no index in memory. vtk.js's own picker draws the scene again with a color per
  cell, or reads each cell through its API. The page posts the part, the face and the point by their
  places in the geometry, with its version, and the renderer finds the numbers in the places that it
  keeps (`_Places`). So the page doesn't get the cells' numbers. The server ignores a click on a
  geometry that the view no longer shows, and refuses a place that the geometry lacks, or a point
  that isn't the cell's. When it no longer keeps the places, it makes the surfaces again outside
  the session's lock (`WebRenderer.work_before`), then takes the lock again to apply the click with
  these places. The session can end meanwhile, and the view can be disabled or go away: the server
  checks both again (`WebSession.handle_event`). It keeps the places of the last image only. So the
  first click after the app shows an earlier image again takes 0.3 to 0.45 s on a million cells,
  where the places of one more image would take 6 MB in each session. The page picks nothing while
  the image isn't the JSON's.
  - **The same answer on Qt.** `QMesh.hit` follows the same rules with VTK's `vtkStaticCellLocator`
    for the faces, made at the first click or text on an image, and kept for the next steps of a
    field. The opaque parts come first, and the see-through cells only where no opaque part is hit.
    A group's face wins at the same depth, and a line counts by its distance on the screen, unless a
    face hides it. `tests/meshpicks.py` holds the places that the tests click on both.
  - **A quad's four points.** The page has a quad as two triangles, and the nearest point can be
    the one that the clicked half lacks. The core writes the quads last, first halves then second
    ones (`MeshSurface.quad_count`), so the script finds the other half by its place.
- **The text at the mouse, from the server.** The page has the positions on the scale, as float32,
  not the values. Once the pointer has rested for 0.15 s, `tell` finds the face as a click does,
  and asks `GET /_composeui/widget/{id}/mesh-text`, with the place and the versions of the
  geometry and of the field shown. The core makes the text for Qt and the web (`MeshHoverText`).
  - **Never another image's value.** The server answers 204 for a version that the view no longer
    shows. `rest` hides the text, sets the pointer's place anew at each move, press, camera or
    image, and cancels the request for the place before. A browser sends only a few requests at
    once: those of old places would make a click wait.
  - **Nothing during a drag.** The timer starts again at each move past 3 pixels, and stops at a
    press. So the triangles are read once per rest, not once per move.
  - **No tool tip on Qt.** The text is a label over the canvas (`HoverLabel`): a Qt tool tip is a
    window of its own, which some Wayland compositors leave on the screen.
- **The orientation axes, in SVG.** vtk.js has no widget like VTK's
  `vtkCameraOrientationWidget`, which Qt shows: its `vtkInteractiveOrientationWidget` is a grey
  cube whose faces it picks in the pointer's moves, in its own time. `meshes.js` draws the axes
  in an SVG over the canvas instead, from the camera at each of its changes. A click on a dot is
  a move of the user's, posted as a turn is. A press on the axes captures the pointer: past 3
  pixels, its moves turn the camera, 2 degrees a pixel (`azimuth`, `elevation`), and its
  release posts the turn instead of the click. When a swap hides the axes during a drag, the
  drag ends and posts its turn: the browser sends no event for a removed element, and the next
  swap would set the server's camera back. The dots are elements of the page, so a test clicks
  them as a user does. The image draws the canvas alone, so the axes stay out of it.
- **The image, made by the page.** Save Image needs no route: the server has no WebGL to draw
  the mesh. `meshes.js` paints the parts in the light theme's colors, with edges twice as
  thick, and vtk.js captures the canvas (`captureImages`, `scale`). With a graphics card, the
  canvas has a pixel per device pixel, so the scale is 2 divided by `devicePixelRatio`: the image
  has two pixels per page's pixel on any screen, as on Qt, and its texts and edges keep their size
  in it. Without one, the script divides by the canvas's own scale too. It captures up to twice as
  large, with edges as much thicker, within the same limits as the canvas, and shrinks the capture
  to smooth it. The script then paints the page's colors again, and draws the capture under the
  title and over the legend on a canvas of its own. The JSON holds what the legend needs: its title,
  the scale's colors and the ticks. The page makes the file's name from the title, as Qt does
  (`image_name`). The markup holds no file name: it would be a changed copy of the title, and a
  view's text must show exactly as set (`test_every_view_text_is_escaped`). vtk.js captures at its
  next draw, which it asks for on a later task. A repaint before then, such as a swap, a field
  loaded or a change of theme, would put the page's colors in the image. So the script draws at
  once, with the view's `traverseAllPasses`, and the capture happens in the click's task. `render()`
  would wait for the next frame while the user holds the mesh. The promise's callback then sets the
  page's colors again, before any other event, and the browser shows no frame without them.
- **Depth offsets.** vtk.js resolves lines on faces with polygon offsets, as VTK does. A
  group's faces come forward, so that they win over the other cells' faces they lie on, and
  their edges come forward as much, so that the edges stay in front.
- **The clipping range before each frame.** vtk.js doesn't reset the camera's clipping range when
  it renders. The script makes the render window and sets the camera before the geometry comes,
  so the range is that of an empty scene. A frame with this range has no usable depth: back faces
  draw over front faces, and hidden edges show through opaque faces. `showGeometry` resets the
  range after it adds the actors and before `paint` renders. `setCamera` and the keyboard
  handler also reset it before a frame; vtk.js's interactor style resets it during a mouse move.
- **One draw per change.** While the user holds a mouse button or a finger on the mesh, vtk.js asks
  for a draw at each frame of the screen, whether the camera moved or not. After the last turn of
  the wheel, it goes on for about 0.8 s. vtk.js has no option to stop these frames. The script uses
  the interactor's `setEnableRender` instead. A change of the camera calls `letDraw`, which calls
  `setEnableRender(true)`, and the end of each frame calls `setEnableRender(false)`: a frame without
  a change draws nothing. Several changes in one frame give one draw. For any other change, such as
  a color, the script calls `draw`, which calls `letDraw` and renders. While vtk.js asks for frames,
  its `render()` does nothing, and the next frame draws the change. A new size empties the canvas:
  the `ResizeObserver` sets the size (`sizeCanvas`), then calls `paint`. While the user holds the
  mesh, it also draws at once, with the view's `traverseAllPasses`: the next frame would come too
  late, after one with an empty canvas. Without a graphics card, a press and a release draw once
  more each, as they change the canvas's size. A plain `render()` draws nothing: call `draw`.
- **The frames of a mesh that left the page.** The release of the mouse no longer reaches a mesh
  that leaves the page while the user holds it. vtk.js would ask for frames for the life of the
  page. So `remove` cancels the frame that vtk.js asked for, and deletes the interactor too.
- **A lost WebGL context.** The browser can take a canvas's context back, such as while the
  computer sleeps, and give it back later without its content. vtk.js would then draw with surfaces
  and shaders that the graphics card no longer holds, and show nothing. So the script listens to
  the canvas's `webglcontextrestored`, and calls `releaseGraphicsResources` on the view's node of
  each surface and on the view. vtk.js sends a surface again for new data only, unless its node
  lets go of it. The context also comes back with its first settings, such as its depth test, which
  vtk.js sets once: the script calls `setInitialized(false)` for them. The next draw sends all of
  it again. The page keeps the mesh, its field, its deformation and the user's camera, and asks the
  server for nothing. Until the context is back, `letDraw` lets no draw through: vtk.js can throw
  in the middle of one, and it then draws no more. A change made meanwhile, such as another field,
  shows at the next draw. During a gesture, the context can go between a change and its
  draw. The interactor's `onAnimation`, just before each frame draws, stops a frame that comes
  before the browser tells of the loss. The canvas's `webglcontextlost` stops the draw of a
  release. Save Image does nothing without a context.
- **The style block of vtk.js.** npm's file starts with a block that adds a `<style>` element,
  the CSS of vtk.js's own widgets, which the page doesn't use. The page's policy refuses it
  (`style-src 'self'`), and the browser would log an error at each load, which the browser
  tests fail on. `make web-deps` removes the block and checks the result's SHA-256, so a
  change of that block upstream fails there. vtk.js needs no `unsafe-eval`; it holds code
  that starts workers from `data:` addresses, in modules the page never calls.
