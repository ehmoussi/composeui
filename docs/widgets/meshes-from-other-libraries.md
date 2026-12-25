# Meshes from other libraries

A class method of [`Mesh`](meshes.md#the-mesh-and-its-groups) makes a mesh of the mesh of another
library, with its groups of cells. ComposeUI doesn't install these libraries: install the one that
your app uses. For example, read a MED file, the format of Code_Aster, with meshlane or with
MEDCoupling:

```python
import meshlane

import composeui as cui


def read_part(path: str) -> cui.Mesh:
    """Get the mesh of a file, its cell sets as groups."""
    return cui.Mesh.from_meshlane(meshlane.read(path))
```

```python
from medcoupling import MEDFileUMesh

import composeui as cui


def read_part(path: str) -> cui.Mesh:
    """Get the mesh of a MED file, the faces and the groups of each level too."""
    return cui.Mesh.from_medcoupling(MEDFileUMesh.New(path))
```

- **meshlane and meshio.** `Mesh.from_meshlane(mesh)` takes a `meshlane.Mesh`, and also a
  `meshio.Mesh`: meshlane continues meshio. Its cell sets become the groups.
  `meshlane.read(path)` reads the formats of meshio, and MED files with h5py
  (`pip install "meshlane[all]"`).
- **MEDCoupling.** `Mesh.from_medcoupling(mesh)` takes a `MEDFileUMesh` or a
  `MEDCouplingUMesh`. A `MEDFileUMesh` gives the cells of each of its levels, for example the
  faces of a volume mesh, and its groups of cells. A structured mesh, such as a
  `MEDCouplingCMesh` or a `MEDFileCMesh`, becomes unstructured first. MEDCoupling has wheels
  for Linux on x86-64 and for Windows, up to Python 3.13 (`pip install medcoupling`).
- **mefikit.** `Mesh.from_mefikit(umesh)` takes a mefikit `UMesh`, with its groups. mefikit
  has no pyramids (`pip install mefikit`).
- **PyVista.** `Mesh.from_pyvista(grid, groups=())` takes an `UnstructuredGrid`, or another
  dataset, such as a `PolyData` or an `ImageData`, which becomes an `UnstructuredGrid` first.
  PyVista has no groups: each name of `groups` names a boolean array of `grid.cell_data`, and
  the group holds the cells where the array is true. For example,
  `grid.cell_data["fixed"] = grid.cell_centers().points[:, 0] < 1.0` and
  `Mesh.from_pyvista(grid, groups=["fixed"])` (`pip install pyvista`). A grid's wedges can
  follow VTK 9.6 or VTK 9.7: a wedge turned the way of VTK 9.6 is turned over.
- **VTK.** `Mesh.from_vtk(dataset, groups=())` takes a `vtkUnstructuredGrid`, or another
  `vtkDataSet`, such as a `vtkPolyData` or a `vtkImageData`, which becomes a
  `vtkUnstructuredGrid` first. It needs VTK only, which the `vtk` extra installs, not PyVista.
  A PyVista dataset is a VTK dataset too. VTK keeps booleans as 0s and 1s: each name of
  `groups` names an array of the cell data that holds booleans, or 0s and 1s. The group holds
  the cells where the array is true, or 1. A dataset of blocks, such as a
  `vtkMultiBlockDataSet`, raises an error: join its blocks first, with a `vtkMergeBlocks`.
- **Cells of higher order.** A cell of higher order, such as a quadratic tetrahedron or a
  Lagrange hexahedron, keeps its corners: the [mesh view](meshes.md) draws its straight edges.
- **Cells left out.** A vertex cell is left out, as it has nothing to draw. A polygon, a
  polyhedron or another kind of cell raises a `ValueError`. With PyVista, split them into
  triangles and tetrahedra first, with `grid.triangulate()`. With VTK, use a
  `vtkDataSetTriangleFilter`.
- **Groups of points.** A mesh has groups of cells only, so the groups of points are left out.

Each method also makes the other library's fields, such as a temperature or a displacement, the
[fields](meshes.md#fields) of the mesh. For example, show a result file colored by its temperature:

```python
import meshlane

import composeui as cui


def show_result(view: cui.MeshView, path: str) -> None:
    """Show the mesh of a result file, colored by its temperature."""
    view.mesh = cui.Mesh.from_meshlane(meshlane.read(path), fields=["temperature"])
    view.shown_field = "temperature"
```

- **The fields kept.** For meshlane, mefikit and PyVista, `fields` names the fields to keep. A
  name that the mesh doesn't have raises a `ValueError`. With `None`, the default, the method
  keeps every field of numbers. When the point data and the cell data have the same name, the
  field is the point data. For MEDCoupling, `fields` holds the fields themselves.
- **Memory.** The mesh copies each field. meshlane and mefikit make a field per time step, so
  for a large result, keep only the fields that the app shows, or show
  [one step at a time](meshes.md#one-step-at-a-time). A field keeps the float32 values of the
  other library (see [Fields](meshes.md#fields)).
- **Values on the cells.** A value per cell goes to its cell, also when the method changes the
  order of the cells. A cell without a value, such as a face under a field of the volume, has
  NaN, which the view draws in grey.
- **meshlane.** The point data and the cell data become fields, except two kinds:
  - meshlane's own data: `point_tags`, `cell_tags`, and the names with a colon, such as
    `gmsh:physical`.
  - VTK's own arrays, whose names start with `vtk`, such as `vtkOriginalCellIds`.

  A field of a MED file names its components, and meshlane makes a field per time step, such
  as `DEPL[1] - 1.5`.
- **MEDCoupling.** A MEDCoupling mesh holds no fields: give them to
  `Mesh.from_medcoupling(mesh, fields=[...])`, a `MEDCouplingFieldDouble` each, on the nodes
  or the cells. A `MEDFileFields` itself raises a `TypeError`. Two functions give a
  `MEDCouplingFieldDouble` of one time step:
  - `ReadField(path, name, iteration, order)` reads a field and the file's mesh again.
  - `MEDFileFields.New(path)[name][step].field(file_mesh)` reads a field on the mesh that
    `MEDFileUMesh.New(path)` read once. `step` is the position of the step, such as -1 for
    the last, not its iteration. Use it to read several fields of a large file.

  A field keeps its name, and its components keep their names without their units. A field
  on the cells of a level has values on that level's cells only. A field on a part of a level's
  cells, which a MED file's profile lists, such as a strain on one group, has NaN on the
  level's other cells, which the view draws in grey. A field on each cell's nodes
  (`ON_GAUSS_NE`), such as a MED file's ELNO field, becomes a field on the
  [cells' corners](meshes.md#values-at-the-corners-of-each-cell). It keeps the values of each cell's
  corners only, not those of the other nodes of a cell of higher order.
- **mefikit.** The fields become fields of the mesh. mefikit has fields on the cells only:
  its MED reader leaves out the fields on the points. It makes a field per time step, such as
  `TEMP_step_1_time_1.5`.
- **PyVista.** The arrays of numbers of `point_data` and `cell_data` become fields, except
  VTK's own arrays, whose names start with `vtk`, such as `vtkOriginalCellIds`.
- **Several values per cell.** A mesh holds a value per point, per cell, or per corner of each
  cell. `Mesh.from_medcoupling` reads a MED file's ELNO field, with a value per node of each
  cell. meshlane gives it as an array of several values per cell, as it gives a field per
  Gauss point (ELGA), and doesn't tell them apart. Such a field named in `fields` raises a
  `ValueError`: read an ELNO field with MEDCoupling. A field per Gauss point, given to
  `Mesh.from_medcoupling` too, raises a `ValueError`. To show one, compute a value per cell,
  such as the largest, with NumPy, and add a [`MeshField`](meshes.md#fields) of it.
