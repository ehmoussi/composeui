# Meshes

A `MeshView` shows a 3D mesh that the user rotates, pans and zooms, for example the mesh of a
part before a simulation, with the groups where it is fixed and where a load applies. For a
diagram in the plane, use a [`DrawingView`](showing-results.md#drawing).

These sections cover the mesh and its groups, the view's camera, what the user clicks and the text
at the mouse, the fields that color the mesh, and what each backend draws. To show a mesh that
another library reads, such as a MED file, see
[Meshes from other libraries](meshes-from-other-libraries.md).
The view needs NumPy, which the `mesh` extra installs. On Qt, install the `vtk` extra instead,
which installs NumPy and VTK. Add it to the extra of your backend:

```bash
pip install "composeui[web,mesh]"      # the web
pip install "composeui[pyside6,vtk]"   # Qt
```

```python
import numpy as np

import composeui as cui


def beam(length: int) -> cui.Mesh:
    """Get a beam of `length` unit cubes along x, its ends in the groups "fixed" and "load"."""
    x, y, z = np.meshgrid(np.arange(length + 1), [0, 1], [0, 1], indexing="ij")
    points = np.column_stack([x.ravel(), y.ravel(), z.ravel()])
    first = 4 * np.arange(length)[:, None]  # the point (x, 0, 0) of each cube
    corners = np.array([0, 4, 6, 2, 1, 5, 7, 3])  # a hexahedron's corners, in VTK's order
    return cui.Mesh(
        points, {cui.CellType.HEXAHEDRON: first + corners}, {"fixed": [0], "load": [length - 1]}
    )


@cui.define_view
class BeamMainView(cui.MainView):
    app_title = "Beam"
    has_file_menu = False  # nothing to save

    beam: cui.MeshView = cui.child(
        cui.MeshView,
        title="Beam",
        description="A beam of 10 cubes, fixed at its left end",
        mesh=beam(10),
        shown_groups=["fixed", "load"],
        other_cells=cui.OtherCells.TRANSPARENT,
    )
```

Save it as `beam.py`, and run it:

```bash
composeui run beam.py
```

Then open http://127.0.0.1:8000 in a browser. For a Qt window, add `--backend qt` to the command.

## The mesh and its groups

- **Points.** `Mesh(points, cells, groups)` takes the points as an array of shape (n, 3), or
  (n, 2) for a mesh in the plane z = 0. A point that is not finite raises an error.
- **Cells.** `cells` maps each `CellType` to an array of shape (m, k): a row per cell, with
  the indices of its k points in the order of VTK and meshio. The kinds are `LINE`,
  `TRIANGLE`, `QUAD`, `TETRA`, `PYRAMID`, `WEDGE` and `HEXAHEDRON`. An index that isn't an
  integer, or that names no point, raises an error.
- **Wedges.** The first triangle of a wedge turns toward its other triangle, by the right-hand
  rule, as in meshio and VTK 9.7. VTK 9.6, the last version for Python 3.9, turns a wedge the
  other way.
- **Groups.** A group maps its name to the numbers of its cells, for example the faces where a
  load applies. The cells are numbered across the kinds, in the order of `cells`: with 10
  hexahedra then 4 quads, the quads are the cells 10 to 13. A number that names no cell
  raises an error.
- **A new mesh.** The mesh copies the arrays and makes them read-only. To change the mesh,
  assign a new `Mesh` to `mesh`. To change its fields alone, assign `mesh.with_fields(fields)`
  (see [One step at a time](#one-step-at-a-time)). `mesh.bounds()` gives the extent of its
  points, and `mesh.group_cells(names)` the numbers of the cells in the groups `names`.

## Camera, groups, and edges

- **Shown groups.** `shown_groups` is empty by default: the view shows the whole mesh in one
  color. With names, it shows the cells of these groups, each group in its color, in the order
  of the list. For example, `shown_groups=["fixed", "load"]` shows the two ends of the beam in
  color. A name that the mesh doesn't have shows nothing.
- **Other cells.** `other_cells` sets how the view draws the cells in none of the shown groups,
  while groups are shown. `OtherCells.TRANSPARENT`, the default, draws them in a grey that the
  groups show through, also a group inside the part. `OtherCells.SHOWN` draws them in an
  opaque grey, and `OtherCells.HIDDEN` leaves them out: the groups show alone. The view
  doesn't draw the edges of these cells.
- **Edges.** `edges` is `True` by default: the view draws the edges of the cells. Set it to
  `False` for a large mesh, whose edges hide its shape.
- **Edge width and color.** `edge_width` is the width of the edges in pixels of the screen, 1
  by default: a screen scaled to 200% shows them half as wide. It must be positive.
  `edge_color` is their color as `#rrggbb`, `#404040` by default, in both themes. Line cells,
  such as beams, stay 2 pixels wide.
- **Automatic fit.** `camera` is `None` by default. The view then fits the cells that it draws,
  seen from the side of +x, -y and +z, or from +z for a flat mesh. They take 90% of the view's
  width or height, whichever they reach first. With `OtherCells.HIDDEN`, the view fits the shown
  groups alone; otherwise, the whole mesh. It fits again when the mesh, the shown groups,
  `other_cells`, the [deformation](#deformation), its scale or the view's size changes. It also
  fits again when `undeformed` goes from `None` to a value, or back.
- **Preset views.** Set `camera` to a `CameraPreset` to fit the cells from one side, for buttons
  such as Front, Top and Iso. `CameraPreset.FRONT` looks from -y, `BACK` from +y, `LEFT` from
  -x and `RIGHT` from +x, with +z up. `TOP` looks from +z and `BOTTOM` from -z, with +y up.
  `ISO` looks from the side of +x, -y and +z, as the automatic fit does. For example,
  `view.camera = CameraPreset.TOP`. The view fits again as it does for `None`.
- **Your own camera.** Set `camera` to a `MeshCamera(position=..., focal_point=...,
  view_up=...)`: where the camera stands, the point it looks at, and the direction that is
  up on screen, (0, 0, 1) by default. `view_up` must point across the line from `position` to
  `focal_point`: for a camera above the mesh, give (0, 1, 0). A new mesh, other groups, a
  deformation or another size then keep the camera. To fit the mesh again, set `camera` to
  `None`, or call `fit_camera()`.
- **Fit again from the user's side.** `view.fit_camera()` fits the cells drawn again, from the
  side that the camera looks from. Call it when the shown groups, `other_cells` or the deformation
  change after the user turned the mesh: only the camera's distance and the point it looks at
  change. It sets `camera` to the camera's `CameraSide`, which `MeshCamera.side()` gives, and the
  view then fits again as it does for a preset. The fit is on the shown groups with
  `OtherCells.HIDDEN` only, as the automatic fit is. With `None`, a preset or a side, the view
  fits already: the call changes nothing. `camera_changed` doesn't emit. As for any fit, a move of
  the user's that hasn't ended yet wins over it, on each backend: see "The user's camera" below.
- **Your own side.** Set `camera` to a `CameraSide(direction=..., view_up=...)` to fit the
  cells from any side: the direction from the cells' center to the camera, of any length, and
  the direction that is up on screen, (0, 0, 1) by default. `view_up` must point across
  `direction`. For example, `view.camera = CameraSide(direction=(1, -2, 1))`.
- **Cameras for a square view.** `MeshView.fitted_camera(mesh)` and
  `MeshView.preset_camera(mesh, preset)` give a `MeshCamera` that shows the whole mesh in a
  view as wide as high: from the side of the automatic fit, or from the side of `preset`. They
  show the mesh as it is, without the view's deformation. Use them to compute a
  camera, such as one that the app moves from.
- **The user's camera.** The user rotates the mesh with the left button, and zooms with the wheel.
  The left button with Shift pans, and with Ctrl, rolls the mesh. On Qt, the middle button pans too,
  and the right button zooms. On the web, two fingers zoom, roll or pan, and the user can also
  rotate the mesh with the arrow keys and zoom with + and -, once the view has the focus. When the
  move ends, `camera` holds the user's camera, a `MeshCamera`, and `camera_changed` emits, with no
  arguments. From the start of the move, the view stops fitting the cells: a fit that code sets
  before the move ends gives way to the user's camera. When code sets `camera`, the signal doesn't
  emit. A disabled view doesn't take the user's moves.
- **Light.** The view lights the mesh from a lamp up and to the left of the camera, which
  turns with it. A face that faces the lamp shows its color as it is, and the others darker,
  by as much as they turn away from it: each side of a box shows in its own shade. Every face
  keeps at least 40% of its color.
- **Without a graphics card, on the web.** On a virtual machine or a remote desktop, the browser
  can draw the mesh with the processor. A drag on the mesh then shows its slanted lines, such as
  its outline and the cells' edges, with steps, so that a large mesh follows the pointer. These
  lines are smooth again once the user releases the mesh. On a HiDPI screen, they keep their steps,
  which are smaller there. The saved image is smooth on any screen, except a very
  large view's. When the browser doesn't tell that it has no graphics card, the lines stay smooth
  during a drag, and a large mesh turns more slowly.
- **Orientation axes.** Set `orientation_axes` to `True` to show the x, y and z axes in the
  top right corner of the view, `False` by default. A dot marks each end of an axis, in red,
  green or blue, with its letter on the plus end. The axes turn with the mesh. When the user
  clicks a dot, the camera looks from that end, from the same distance: with +z up, or with
  +y up along z, as the preset views do. The click is a move of the user's: `camera` holds
  the new camera and `camera_changed` emits. A drag that starts on the axes turns the camera
  as a drag on the mesh does, and the click on a dot counts only without a drag. Qt draws
  VTK's `vtkCameraOrientationWidget`, whose minus dots are as bright as the plus ones, and the
  web an SVG over the canvas.
- **Height.** `height` is in pixels, 400 by default.
- **State.** The [study](../user-guide/core-concepts.md#studies) saves `camera`, `shown_groups`,
  `other_cells`, `shown_field`, `shown_component`, `deformation` and `deformation_scale`. A saved
  `None`, `CameraPreset` or `CameraSide` fits the mesh again. A version of ComposeUI before
  `CameraSide` doesn't open a study that saved one. The study doesn't save `mesh`, `edges`,
  `edge_width`, `edge_color`, `undeformed`, `orientation_axes`, `height`, `field_range`,
  `color_scale`, `value_format`, the title or the description. After a study opens, build the mesh
  again from the model. An app that picks a scale for each field sets `color_scale` again too.

## What the user clicks

`clicked` emits a `MeshPick` when the user clicks the mesh: the cell, the point and the groups
under the pointer. For example, an app shows the cell that the user clicks, to give it a load:

```python
import composeui as cui

points = [(x, y, 0) for x in range(3) for y in range(2)]
quads = [[0, 2, 3, 1], [2, 4, 5, 3]]  # two squares that share the points 2 and 3


@cui.define_view
class PlateMainView(cui.MainView):
    app_title = "Plate"
    has_file_menu = False  # nothing to save

    plate: cui.MeshView = cui.child(
        cui.MeshView,
        title="Plate",
        mesh=cui.Mesh(points, {cui.CellType.QUAD: quads}, {"left": [0], "right": [1]}),
        shown_groups=["left", "right"],
    )
    chosen: cui.LabelView = cui.child(cui.LabelView, text="Click a cell")

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.plate.clicked.connect(self.choose)

    def choose(self, pick: cui.MeshPick) -> None:
        self.chosen.text = f"Cell {pick.cell}, near the point {pick.point}, group {pick.group}"
```

- **The cell.** `cell` is the number of the cell clicked, as in a group (see
  [The mesh and its groups](#the-mesh-and-its-groups)): `mesh.fields[name].values[pick.cell]` is
  its value in a field on the cells. Where a 2D cell lies on the face of a 3D one, as in the skin
  of a MED mesh, it is the 2D cell.
- **The point.** `point` is the number of the point nearest to the click, among those of the face
  clicked.
- **The groups.** `group` is the shown group whose color the place has, or `None` for a cell in
  none of `shown_groups`. `groups` has the name of every group of the mesh that holds the cell,
  shown or not.
- **From 0, in the mesh's order.** The numbers are the rows of the arrays given to `Mesh`: they can
  differ from those of a solver's file, which often start at 1. `Mesh` numbers the cells kind after
  kind, so a mesh from [another library](meshes-from-other-libraries.md) whose kinds are mixed
  has its cells in another order there.
- **See-through cells.** With `OtherCells.TRANSPARENT`, a click goes through the grey cells to the
  colored group behind them, as the eye does. It gives a grey cell where no group is behind.
- **Line cells.** A click at most 4 pixels from a line cell, such as a beam, gives this cell.
- **No drag.** A press that goes 3 pixels away or more turns the mesh, and emits nothing. A click
  beside the mesh, on the orientation axes, or on a disabled view emits nothing either.
- **From the keyboard.** Once the view has the focus, Enter gives the cell at the center of the
  view.

## The text at the mouse

Once the mouse rests on the mesh for 0.15 seconds, a text shows beside it. For example, on a mesh
colored by the `XX` component of a field `Stress` (see [Fields](#fields)):

```text
Cell: 159123
Point: 80412
Stress (XX): 123.45678
```

- **The same place as a click's.** The cell and the point are those that `clicked` would give (see
  [What the user clicks](#what-the-user-clicks)), with the same numbers from 0.
- **The exact value.** The value has all its digits, as the field holds it: `value_format` is for
  the legend only. A cell or a point without a value (NaN) shows `-`. The magnitude is computed
  from the components, and has all the digits of a Python `float`.
- **A field on the points or the corners.** The value is that of the point shown, not the color's,
  which changes from one point to the next. A field on the corners gives the value that the cell
  has at this point.
- **The skin of 3D cells.** A 2D cell on the face of a 3D one can show the color of the 3D cell.
  The text then names the cell that has the value: `Stress (XX): 123.45678 (cell 12)`.
- **Never another step's value.** When the camera or what the mesh shows changes, such as its
  step, the text goes. It comes back with the new value if the mouse still rests there.
- **Without a mouse.** A tap on the web, or Enter, shows the text too. Nothing shows during a
  drag, or on a disabled view.

`hover_texts` holds the texts, in the user's language, by what each line is for:

| Key | Default text | Placeholders |
| --- | --- | --- |
| `cell` | `Cell: {number}` | `{number}`, the cell's |
| `point` | `Point: {number}` | `{number}`, the point's |
| `value` | `{field}: {value}` | `{field}`, the field's name with its component, and `{value}` |
| `value_of_cell` | `{field}: {value} (cell {number})` | those of `value`, and `{number}`, that of the 3D cell that has the value |

Leave a key out to show no such line, or give an empty `dict` for no text at all. A text of your
own for `value` needs one for `value_of_cell` too: without it, a 2D cell on a 3D one shows no value.

`{number}` takes the format of an `int` that shows all its decimal digits, such as `{number:,}`,
with a width of 99 at most. `{field}` and `{value}` are texts: they take no format. Another key,
placeholder or format, or a conversion such as `{number!r}`, raises `ValueError`. When a translation
has such a mistake, or not the same placeholders as the text, the text shows as written in the code,
and the log names the translation. Write a format in the text of the code too:
[the check of the catalogs](../user-guide/translation.md#checking-the-catalogs) refuses one that
only the translation has.

This view names the cells its own way, and the next one shows no text:

```python
import composeui as cui

cube = cui.MeshView(
    hover_texts={
        "cell": "Element {number}",
        "value": "{field} = {value}",
        "value_of_cell": "{field} = {value} (element {number})",
    }
)
still = cui.MeshView(hover_texts={})
```

## Fields

A field holds values on the points, on the cells, or on the corners of each cell of a mesh,
such as a temperature, a displacement or a stress. The view colors the mesh by one field, through a
[color scale](color-scales.md), and shows the scale's legend under the mesh.

| Web | Qt |
| --- | --- |
| ![The beam is colored by the DZ component of its displacement](../images/guide/mesh-field-web.png) | ![The beam is colored by the DZ component of its displacement, on Qt](../images/guide/mesh-field-qt.png) |

```python
import numpy as np

import composeui as cui


def loaded_beam(length: int) -> cui.Mesh:
    """Get a beam of `length` unit cubes along x, with a temperature and a displacement."""
    x, y, z = np.meshgrid(np.arange(length + 1), [0, 1], [0, 1], indexing="ij")
    points = np.column_stack([x.ravel(), y.ravel(), z.ravel()])
    first = 4 * np.arange(length)[:, None]  # the point (x, 0, 0) of each cube
    corners = np.array([0, 4, 6, 2, 1, 5, 7, 3])  # a hexahedron's corners, in VTK's order
    along = points[:, 0]
    sag = -0.01 * along**2
    return cui.Mesh(
        points,
        {cui.CellType.HEXAHEDRON: first + corners},
        fields={
            "Temperature": cui.MeshField(20 + 5 * along, on=cui.FieldLocation.POINTS),
            "Displacement": cui.MeshField(
                np.column_stack([np.zeros_like(sag), np.zeros_like(sag), sag]),
                on=cui.FieldLocation.POINTS,
                component_names=["DX", "DY", "DZ"],
            ),
        },
    )


view = cui.MeshView(
    title="Beam",
    mesh=loaded_beam(10),
    shown_field="Displacement",
    shown_component=2,  # DZ
)
```

- **A field.** `MeshField(values, on=...)` takes an array of shape (n,), a value per point or
  cell, or (n, k), k components per point or cell. `on` is `FieldLocation.POINTS`,
  `FieldLocation.CELLS` or `FieldLocation.CORNERS` (see
  [Values at the corners of each cell](#values-at-the-corners-of-each-cell)). NaN means
  "no value". A value that isn't a number, or that is infinite, raises an error. The field
  copies the values and makes them read-only.
- **Its type.** A field keeps float32 values in float32, which takes half the memory. It makes
  the other numbers float64. For a large result with many steps, give float32 values when the
  solver wrote them in float32. `np.full(count, np.nan)` makes a float64 array, and joining it to
  float32 values gives float64: write `np.full(count, np.nan, dtype=values.dtype)`. `values` has
  the type kept, so convert it with `field.values.astype(float)` before a computation that needs
  more digits than float32 holds.
- **Its components.** `component_names` names each component in the legend. By default, a field
  of 2 or 3 components names them X, Y and Z, and another field 0, 1, 2 and so on.
- **The mesh's fields.** `Mesh(..., fields=...)` maps a name to each `MeshField`. A field of
  another count of values than the mesh's points, cells or cells' corners raises an error. To
  change a field, assign a mesh made by `with_fields` (see
  [One step at a time](#one-step-at-a-time)).
- **The field shown.** `shown_field` is `None` by default: the view shows the groups' colors.
  With a name, the view colors the mesh by that field. A name that the mesh doesn't have shows
  the mesh in grey, without a legend.
- **The component shown.** `shown_component` is the number of the component, from 0. `None`, the
  default, shows the magnitude of the components, as in ParaView. A component that the field
  doesn't have shows the mesh in grey, without a legend. When the app shows another field, set
  `shown_component` again: the new field can lack the component of the previous one.
- **The range.** `field_range` is `None` by default: the colors go from the lowest to the highest
  value of the component shown, and change with the component. Set it to `(low, high)` to keep a
  range. A scale with its own `low` or `high` keeps that end, whatever the values or
  `field_range`. A value past an end takes the color of that end. With a
  [`LogSpacing`](color-scales.md#logarithm-bands-and-inverted-colors), a range from 0 or less starts
  from the lowest value over 0 of this mesh. For two meshes side by side, compute this low from the
  values of both, with `scale.usable_low(low, values)`.
- **The colors.** `color_scale` is `ColorScale.sequential()` by default. The view interpolates
  the values across a face, then colors them, so a field on the points shows smooth colors. With
  the `bands` of the scale, the edges between the colors are lines of equal value.
  A field on the cells colors each cell in one color. A point or a cell without a value is grey.
- **With groups.** With `shown_groups`, the field colors the cells of the shown groups only.
  `other_cells` draws the other cells, as without a field.
- **2D cells on 3D cells.** The skin of a MED mesh holds 2D cells on the faces of its 3D cells.
  The view draws one face there. It shows the value of the 3D cell, or the value of the 2D cell
  when the 3D cell has none. A 3D cell outside the shown groups gives no value: a group of the
  skin alone is grey in a field that only the 3D cells have. Without a field, the face has the
  color of the 2D cell's group. When several shown groups have a 2D cell there, the last one in
  `shown_groups` gives the color.
- **The legend.** The legend names the field, and its component for a field of several
  components, for example "Displacement (DZ)" or "Displacement (Magnitude)". `magnitude_text`
  holds the text of the magnitude, "Magnitude" in English, as ComposeUI's other texts.
  `value_format` sets how the legend writes its values, such as `"{:.3g}"` for 3 significant
  digits (see [A color legend](color-scales.md#a-color-legend)).

### Values at the corners of each cell

A solver often computes a value at each node of each cell, such as a stress, and two cells
that share a point give it two values there: a MED file's ELNO field holds them. A field on
the points would keep one value per point, a mean that hides the jump between the cells and
lowers a peak. A field on `FieldLocation.CORNERS` keeps a value per corner of each cell.

| Web | Qt |
| --- | --- |
| ![Two cells colored by the stress at their corners: it changes across each cell and jumps at the side that they share](../images/guide/mesh-corner-field-web.png) | ![Two cells colored by the stress at their corners: it changes across each cell and jumps at the side that they share, on Qt](../images/guide/mesh-corner-field-qt.png) |

```python
import numpy as np

import composeui as cui

points = [(x, y, 0) for x in range(3) for y in range(2)]
quads = [[0, 2, 3, 1], [2, 4, 5, 3]]  # two squares that share the points 2 and 3
# a row per corner of each quad: the quads in turn, each one's corners in its points' order
stress = np.array([80, 120, 120, 80, 30, 50, 50, 30])
view = cui.MeshView(
    title="Plate",
    mesh=cui.Mesh(
        points,
        {cui.CellType.QUAD: quads},
        fields={"Stress": cui.MeshField(stress, on=cui.FieldLocation.CORNERS)},
    ),
    shown_field="Stress",
)
```

- **The order of the values.** The values have a row per corner of each cell: the cells in the
  mesh's order, across the kinds of cells of `cells`, and the corners of each cell in the order
  of its points. A cell has as many corners as points, such as 3 for a triangle and 8 for a
  hexahedron, so the field needs no offset of each cell's first value.
- **The colors.** On Qt and the web, each face of the surface takes its own cell's values at its
  corners, which the view interpolates across the face. At a point that two cells share, each cell
  shows its own value: a jump between two cells shows as a change of color along their edge. The
  mesh's points stay shared: the view copies the points of the faces drawn only, while a field on
  the corners shows.
- **Deformation.** A field on the corners can't deform the mesh (see
  [Deformation](#deformation)). It colors a deformed mesh as the other fields do.

The [Heat sink results](../examples-guide.md#heat-sink-results) example reads its von Mises stress
on the corners of its cells from a VTU file, whose cells hold a component per corner.

### One step at a time

A mesh with a field for each step of a computation holds the values of every step in memory. To
hold only those of the step shown, keep a mesh without fields. At each step, read the step's
values, and make a mesh with them. `mesh.with_fields(fields)` gives a new mesh that shares the
points, cells and groups of `mesh`: only the fields take more memory.

In this example, a [slider](text-number-and-date-fields.md#slider) picks the step, and a
[reactive method](../user-guide/reactive-methods.md) makes the mesh of that step:

```python
import numpy as np

import composeui as cui

LAST_STEP = 20
x, y, z = np.meshgrid(np.arange(11), [0, 1], [0, 1], indexing="ij")
points = np.column_stack([x.ravel(), y.ravel(), z.ravel()])
first = 4 * np.arange(10)[:, None]  # the point (x, 0, 0) of each cube
BEAM = cui.Mesh(points, {cui.CellType.HEXAHEDRON: first + [0, 4, 6, 2, 1, 5, 7, 3]})


def read_temperature(step: int) -> np.ndarray:
    """Get the temperature of each point at `step`: your app reads it in a file of results."""
    return 20 + 80 * step / LAST_STEP * np.exp(-BEAM.points[:, 0] / 4)


@cui.define_view
class HeatedBeamMainView(cui.MainView):
    app_title = "Heated beam"
    has_file_menu = False  # nothing to save

    step: cui.SliderView = cui.child(cui.SliderView, minimum=0, maximum=LAST_STEP)
    beam: cui.MeshView = cui.child(
        cui.MeshView,
        title="Beam",
        shown_field="Temperature (°C)",
        field_range=(20, 100),  # the same colors at each step
    )

    @cui.reactive
    def show_step(self) -> None:
        values = read_temperature(self.step.value)
        field = cui.MeshField(values, on=cui.FieldLocation.POINTS)
        self.beam.mesh = BEAM.with_fields({"Temperature (°C)": field})


if __name__ == "__main__":
    cui.run(HeatedBeamMainView)
```

- **The fields of the new mesh.** It has the fields given, and no other. To add a field to those
  of `mesh`, give them too: `mesh.with_fields({**mesh.fields, "Displacement": displacement})`.
  `mesh` itself doesn't change.
- **Memory.** The values of a step leave the memory once each view that showed them shows another
  mesh. On a surface of 209,000 points and 208,000 quads, all in a group, a field takes 1.7 MB in
  float64. The points, cells and groups take 13 MB, which each
  `Mesh(mesh.points, mesh.cells, mesh.groups, fields)` copies.
- **Each step takes the time to read it.** When a step takes long to read, read it in a
  [task](../user-guide/tasks.md), so that the app stays responsive. When the user must see each
  step without a wait, and the memory allows it, give the mesh the fields of all the steps instead.
- **What the view keeps.** The view keeps its surface and the user's camera. On the web, the
  browser gets the values of the new step, not the points and the cells.

## Deformation

The view can draw the mesh deformed by a field on its points, such as the displacement that a
solver computes. A displacement is often small beside the mesh: a scale magnifies it, so that
the deformed shape shows.

| Web | Qt |
| --- | --- |
| ![A cantilever beam bent down by 30 times its displacement, in a rainbow by it, with the legend, and the edges of the straight beam in grey](../images/guide/mesh-deformation-web.png) | ![A cantilever beam bent down by 30 times its displacement, in a rainbow by it, with the legend, and the edges of the straight beam in grey, on Qt](../images/guide/mesh-deformation-qt.png) |

```python
import numpy as np

import composeui as cui

nx, ny, nz = 21, 5, 5  # points along x, y and z: 20 by 4 by 4 cubes
x, y, z = np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij")
points = np.column_stack([x.ravel(), y.ravel(), z.ravel()])
i, j, k = (
    axis.ravel()
    for axis in np.meshgrid(np.arange(nx - 1), np.arange(ny - 1), np.arange(nz - 1), indexing="ij")
)
# a hexahedron's corners in VTK's order: the bottom face, then the top one
corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
hexahedra = np.column_stack([((i + dx) * ny + j + dy) * nz + k + dz for dx, dy, dz in corners])
# clamped at x = 0 and loaded at its free end, which goes 0.2 down
along = points[:, 0] / (nx - 1)
sag = -0.1 * along**2 * (3 - along)
displacement = np.column_stack([np.zeros_like(sag), np.zeros_like(sag), sag])
beam = cui.Mesh(
    points,
    {cui.CellType.HEXAHEDRON: hexahedra},
    fields={"Displacement": cui.MeshField(displacement, on=cui.FieldLocation.POINTS)},
)
view = cui.MeshView(
    title="Cantilever beam",
    mesh=beam,
    shown_field="Displacement",  # colored by its magnitude
    color_scale=cui.ColorScale.rainbow(),
    deformation="Displacement",
    deformation_scale=30,  # the free end 6 down, 1.5 times the beam's height
    undeformed=cui.UndeformedEdges(),  # the straight beam, in grey
    # from the side of the free end, above it: the bend and the section
    camera=cui.MeshCamera(position=(34, -26, 16), focal_point=(10, 2, -1)),
)
```

- **The deformation.** `deformation` is `None` by default: the view draws the points where the
  mesh has them. With the name of a field on the points, of 2 or 3 components, the view moves
  each point by the field's value times `deformation_scale`. A field of 2 components moves the
  points in x and y. A point without a value (NaN) stays where it is. On a large mesh, give 0
  instead of NaN in a field that only deforms: with NaN, each view that shows the deformation
  keeps a copy of the values with 0 in place of NaN. It also keeps a copy of a field of 2
  components, with 0 along z.
- **A field that can't deform.** A name that the mesh doesn't have, a field on the cells or
  their corners, or a field of 1 or of more than 3 components draws the mesh as it is, without
  an error.
- **The scale.** `deformation_scale` is 1 by default: the true displacement. It must be finite.
  0 draws the mesh as it is, and a negative scale moves the points the other way. A change of
  the scale alone makes no surface again: the view moves the points that it draws, so a slider
  can set it.
- **The mesh before its deformation.** `undeformed` draws the mesh as it is beside the deformed
  one, in grey, so that the user sees how far each part moved. It is `None` by default: the view
  draws the deformed mesh alone.
  - `UndeformedEdges()` draws the edges of the cells, `edge_width` wide, also with `edges=False`.
    The colors of a field stay true between them. On a fine mesh, the edges are dense.
  - `UndeformedSurface()` draws the surface, which stays clear on a fine mesh. Where it stands in
    front of the deformed mesh, it changes the colors of a field, which then no longer match the
    legend.
  - `opacity` goes from 0, invisible, to 1, opaque: 1 by default for the edges, and 0.3 for the
    surface. For example, `view.undeformed = cui.UndeformedSurface(opacity=0.5)`.

  With shown groups, only these groups are drawn before their deformation, not the other cells.
  Without a deformation, or with a scale of 0, the view draws nothing more. A deformed mesh that
  grows on all sides, such as a part that heats up, hides the mesh before it. A click and the text
  at the mouse find the deformed mesh only.
- **With a field and groups.** The deformation moves the cells of the shown groups and the other
  cells. A field colors the deformed mesh as it colors the mesh. The deformation and the field
  shown can be the same field or two others.
- **The fit.** The automatic fit, the preset views and a `CameraSide` fit the deformed mesh, again
  at each change of the deformation or of its scale: the deformed shape stays whole and centered,
  and the camera moves away as it grows. With `undeformed`, the fit holds the mesh before its
  deformation too. The side of the automatic fit is the one of the mesh as
  it is: a flat mesh that bends out of its plane stays seen from +z. A `MeshCamera`, such as the
  user's after a move, stays: call `fit_camera()` to fit the deformed mesh from its side. To keep
  the view still while the scale changes, set `camera` to a `MeshCamera`.

## The image of the view

A Save Image button beside the title saves what the view shows as a PNG file, for a report.
The image holds the title, the mesh as the user turned it, and the legend of the field, not the
orientation axes. It is twice the size of the view on the screen, and its background is light,
also under a dark theme. The screen keeps its own colors.

The file is named after the title, such as `Heated beam.png`, or `mesh.png` without a title.

- **Qt** asks where to save the file. VTK draws the mesh again, at twice the size of its
  canvas. Where Qt shows the description instead of the mesh, it shows no button.
- **The web** downloads the file. three.js draws the mesh again in the browser: the server makes
  no image. In a browser without WebGL 2, the button doesn't show.

`save_image_text` sets the button's text, "Save Image" by default, which is translated like
the other built-in text. A disabled view disables its button too.

## What each backend draws

- **Qt** shows the outer surface of the mesh, which VTK draws in Qt's own OpenGL widget, with
  the `vtk` extra. It draws on Linux, with X or Wayland, on Windows and on macOS. On a Qt
  platform without OpenGL windows, such as `offscreen` for tests, or without VTK, the view
  shows its title and its `description`, and logs a warning. The legend of a field is a Qt
  widget under the mesh, also under the description. Qt keeps the surface while only the field,
  its range or the deformation changes. It also keeps it for a new mesh with the same points,
  cells and groups, such as the next step of a computation.
- **The web** shows the same surface, which three.js draws in the browser with WebGL 2. The browser
  loads three.js once the page shows its first mesh. In a browser without WebGL 2, the view shows
  its title and its `description`. The legend of a field is HTML under the mesh. When the field, the
  deformation or the mesh changes, such as at each step of a computation, the page keeps the last
  image, its title and its legend until the next one is whole.
- **Large meshes on the web.** The server sends the outer surface, not the cells: a block of
  1,000,000 hexahedra sends 3.1 MB, 0.01 MB compressed, which the server makes in about 0.6 s. A
  surface of 1,000,000 triangles, such as a skin mesh, sends 30 MB. Compressed, it takes about
  1 MB when the points and the triangles are numbered along a grid, and up to 16 MB when their
  numbers follow no order. No coordinate is rounded, beyond the float32 that the browser draws.
  The browser keeps the surface: the server sends it again only when the points, cells or groups
  of `mesh`, `shown_groups` or `other_cells` change. The
  server doesn't keep it once sent, except for a field on the cells' corners. It makes it again for
  a browser that lost it. A field sends a number of 4 bytes per point or per face of the surface,
  apart from the surface: a change of the field shown, its component or its range sends the field
  again, not the surface. A field on the cells' corners sends a number per corner of each face: a
  surface of 2,000,000 triangles sends 24 MB, which the server makes in about 0.3 s. A deformation
  sends 12 bytes per point of the surface, apart from the surface too, and a change of its scale
  sends no points: the browser moves them. `undeformed` sends no points either: the browser has
  them. Without a graphics card, as on a virtual
  machine, the browser turns such a mesh more slowly, and shows steps during a drag (see
  [Camera, groups, and edges](#camera-groups-and-edges)).
- **Textual** doesn't show a `MeshView`. The other views of the app still show.

| Web | Qt |
| --- | --- |
| ![A floor colored by a distance, with the edges of its cells, in the browser](../images/widgets/MeshView-web.png) | ![The same floor and its edges, on Qt](../images/widgets/MeshView-qt.png) |

To show a table of the groups instead on a backend without meshes, see
[Adapt the views to the backend](../user-guide/running-the-app.md#adapt-the-views-to-the-backend).

The [Heat sink results](../examples-guide.md#heat-sink-results) example,
[`heatsink/results.py`](../../src/examples/heatsink/results.py), reads VTU files with VTK, and shows
their groups, their temperature, their stress on the cells' corners, their deformation and the
preset views. Two heat sinks side by side follow each other's camera with `camera_changed`.

## More about meshes

This section of the page has a page of its own:

<!-- Keep the bookmarks of the sections that this page held next to their links. -->

- <a id="meshes-from-other-libraries" name="meshes-from-other-libraries"></a>
  [Meshes from other libraries](meshes-from-other-libraries.md)
