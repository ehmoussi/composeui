# Pipe in 3D with ComposeUI, after its corrections

**A variant of `../composeui-first`,** the app that a developer wrote from the text alone, with ComposeUI
0.6.0. The first measures showed weak points of ComposeUI. It was then corrected, and this app
adapted to the corrected version, by the author of the benchmark. `../composeui-0-7-0` is the first app, unchanged, with ComposeUI 0.7.0.
The differences:
- The version of ComposeUI: 0.7.0.
- The server makes the values of a step when a page shows it, with `Mesh.with_fields`, and keeps the
  last 16. The first app made those of the 21 steps before the first page.
- The values stay 32-bit floats: the outline's empty values no longer make them 64-bit.

**Design.** `app.py` holds the views; two reactive methods follow the controls: one starts a task for
a pipe that is cut or lacks a layer, the other shows the mesh. `meshes.py` makes the meshes with VTK.
`style/pipe.css` is the only browser code. "Step" is a number, with a slider beside it.

**3D package.** `MeshView`, a view of ComposeUI itself: the first choice, so none before
it to rule out. Last release: 0.7.0, 2026-12-27. It needs NumPy, and draws
with the vtk.js that ComposeUI ships. VTK 9.7.3 finds the outside of the hexahedra, cuts them and
finds the sharp edges of the undeformed shape: `MeshView` cannot cut a mesh, nor show two shapes.

**The image is drawn in the browser,** with WebGL, at each size.

**What is sent.** For a size, the quadrangles of the outside as triangles, compressed. For a step, a
32-bit position on the color scale per node of the outside, not the value itself, and three 32-bit
numbers more per node with a deformation. The browser keeps what it received: a step seen again
sends only HTML. The server holds the outside of the whole pipes, made before the first page, and
the values of the last 16 steps shown, shared by the sessions. A cut, or a hidden layer, is made
again at each step, in a task: the page asks for its result after 0.05 s, then less and less often.

"Value" shows the value at the node nearest to a click. `MeshView` also shows it by itself
where the mouse rests.

**What does not meet the text, or hardly**
- The ticks of the legend are round numbers, and no option shows the two limits. They are in the
  legend's title instead, those of the field over all the steps. When the user narrows the scale,
  the narrowed limits are in the ticks (when they are round) and in "Shown", not in this title.
- The server does not know when the browser has drawn a mesh. The stylesheet shows "Loading Large" in
  place of "Shown" while the 3D view has `aria-busy`, which only the technical guide mentions.
- A drag of the slider reports its value once the handle rests for 150 ms: the view follows the
  stops, not each step. The keys and the number field report each change.
- "Undeformed shape" is the outline: the sharp edges, so the circles of the ends and the cut's edges.
- With "Edges" on a cut that goes through hexahedra, the edges are those of the cells VTK makes.

**Hard or surprising,** as the first app's developer found with 0.6.0; not checked again. A public
field of one's own that no renderer knows, such as `total: int = 0`, raises
`MissingRefreshAttributeFunctionError` at its first change once the page is shown, on a main view or
a child view; the page on reactive methods has such a field (`delivery_prices`), run without a page.
A camera preset fits again at each deformation, as documented: the app gives `MeshCamera`s. When
changes follow each other quickly, some requests for a field or a mesh get a 404 in the browser's
console; the view still ends on the last choice.

**A reload** keeps the session: the choices, the camera and the field values stay. The tabs of a
browser share one session; two browsers never do.

**Pages followed:** Meshes ("One step at a time" for this variant), Meshes from other libraries,
Color scales, Laying out views, Forms, Reactive methods, Tasks, The app's look, The main view
(status bar zones), The web backend, Serving the app to other users, and The mesh view on the web
(technical guide).

**Packages:** `requirements.txt` pins every one. `setup.sh` needs `uv`, which finds Python 3.12.

## Other documented features of the 3D view

- Values on the cells, or at the corners of each cell, beside those at the nodes; NaN shows in grey
- A component of a vector field, or its magnitude
- Named groups of cells in their own colors, with the other cells hidden, grey, or transparent
- Orientation axes that turn with the mesh, and whose ends are clicked to look from them
- Preset views (front, back, left, right, top, bottom, iso), a view from any side, and a fit
- A signal when the user moves the camera, to link two views
- The view enlarged to the window
- Diverging, sequential, rainbow, and own color scales; the format of the legend's values
- The width and the color of the edges
- The middle button pans; on the keyboard, arrows turn, + and - zoom
- Line, triangle, quadrangle, tetrahedron, pyramid, wedge and hexahedron cells, mixed in a mesh
- Meshes from VTK, PyVista, meshio, meshlane, MEDCoupling (MED files), and mefikit
- The same view in a Qt window
