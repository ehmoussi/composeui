# Pipe in 3D, with FastAPI and React

**Design.** `main.py` serves the page and raw arrays; `surface.py` makes, with VTK, the outside of
the hexahedra to show. The page (`web/src`) holds what the user chooses in one React state. A
TanStack Query "frame" gathers all that an image needs (surface, limits, values, displacements):
the page draws the last whole frame until the next one is there, so the image, the legend and
"Shown" always agree. A newer choice aborts the requests of the older one for values, not the one
for the mesh: this is why a step asked during a loading is kept, and why quick changes end on the
last one.

**3D package.** React Three Fiber 9.8.2 (its last release, December 2026) with three.js 0.188.0
(December 2026), and drei 10.7.9 for the mouse. Choice 3 of the list. Choice 1 does not exist: the
charts of shadcn/ui are Recharts, in 2D, and FastAPI, React and Base UI have no 3D. Choice 2: in
the pages of their documentation that I searched, none names a package for 3D meshes. `three-mesh-bvh` 0.10.1 finds
the triangle under the pointer. `vtk` 9.7.3 runs on the server for the geometry only. TanStack Query is
5.108.9, and the React Compiler 1.0.0. The versions of all packages are in `requirements.txt` and `web/package-lock.json`.

**Where the image is drawn.** In the browser (WebGL), at the three sizes. Every triangle of the
outside is drawn in each image. Antialiasing is off: it halved the images per second of Large without
a graphics card. A screen of high density gets 2 pixels per point, which smooths the lines. Shading is flat, so a deformation needs no normals.

**What is sent.** Per size: the points (float32) and triangles of the outside, 7.5 MB for Large.
Per step: the value of each point of the outside, a 32-bit float: 42 kB, 206 kB, 830 kB. With a
deformation, three more floats per point. Nothing is rounded. "Low", "High" and the deformation factor send nothing. The browser's
cache keeps the arrays for an hour: a step seen before sends nothing. The arrays are not compressed.

**The server** makes the three meshes and the values of all the steps before it answers: about 4 s.
Cuts and layers are made when first asked (0.1 to 0.8 s for Large), then shared by the sessions. VTK holds
Python's lock meanwhile, so the other sessions wait.

**Reload.** The page starts again with the first values and the first camera: nothing is stored.

**Features.** All of the second table are there.
- The cut goes through the hexahedra: VTK clips them, and gives the weights to interpolate the nodes.
  With "Edges", the cut hexahedra also show the lines of the pieces that VTK makes of them.
- "Undeformed shape" shows the sharp edges of the pipe (its ends, and those of the cut), not all.
- "Value" interpolates the values of the triangle under the pointer. It is that of the last place
  pointed at: it follows a new step or field, not a camera moved by "Front view".

**What was hard or missing.**
- No ready viewer of results: legend, saved image with its legend, "Front view", and the drawing of a
  mesh from arrays are code of the app.
- three.js draws the diagonals of the quadrangles with `wireframe`: VTK gives the real edges.
- three.js's `clippingPlanes` leaves a cut hollow: hence VTK.
- React Three Fiber looks for the pointer among all the triangles at each move of the mouse (60 ms
  for Large): hence `three-mesh-bvh`.
- shadcn/ui has no number field: `number-input.tsx` gives its style to the one of Base UI. Its slider
  gave no name to its thumb: one line added in `ui/slider.tsx`.

**Documentation followed.** FastAPI: Frontend, Lifespan Events, Classes as Dependencies, Custom
Response, GZipMiddleware. React Three Fiber: Scaling performance, Performance pitfalls, Events.
shadcn/ui: Vite, CLI, Field, Slider, Select. Base UI: Number Field. `@vitejs/plugin-react`: React
Compiler. The code that shadcn/ui wrote is in `web/src/components/ui`, `web/src/index.css` and
`web/src/lib/utils.ts`.

**Not met:** nothing known. No package here sends usage statistics from the page or the server.

## Other documented features an engineer would use

- `TransformControls`, `PivotControls` (drei): move a cutting plane with the mouse.
- `Html`, `Line` (drei): notes and dimensions attached to the pipe.
- `GizmoHelper` with `GizmoViewport` or `GizmoViewcube` (drei): axes, and standard views by a click.
- `OrthographicCamera` (drei): a view without perspective.
- `CameraControls` (drei): animated moves, fit to a box, saved views.
- `View` (drei): several synchronized views on one page.
- `Raycaster`, `three-mesh-bvh`: selections by a box or a lasso.
- `AnimationMixer`, morph targets (three.js): animate the deformation.
- `GLTFExporter`, `STLExporter`, `PLYExporter` (three.js): export the shape.
- `InstancedMesh` (three.js): arrows for a field of vectors.
- WebXR (three.js): the pipe in virtual reality.
