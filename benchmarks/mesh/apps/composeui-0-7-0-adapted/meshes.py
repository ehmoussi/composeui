"""The meshes that the page shows: the outside of a pipe, its fields and its outline.

VTK finds the outside, once for each whole pipe, and again for each step of a pipe that a cut or a
hidden layer opens. The sessions share the whole pipes, whose values are made for the steps shown.
"""

from __future__ import annotations

from functools import cache, lru_cache
from typing import TYPE_CHECKING

import attrs
import composeui as cui
import numpy as np
from numpy.typing import NDArray
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import (
    VTK_HEXAHEDRON,
    vtkCellArray,
    vtkPlane,
    vtkUnstructuredGrid,
)
from vtkmodules.vtkFiltersCore import vtkFeatureEdges
from vtkmodules.vtkFiltersGeneral import vtkTableBasedClipDataSet
from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter

from part import FIELDS, SIZES, Part, build

if TYPE_CHECKING:
    from vtkmodules.vtkCommonDataModel import vtkDataSet, vtkPolyData

#: the group of the pipe's faces: the other cells of a mesh are the lines of its outline
PIPE = "Pipe"
#: the names of the arrays of a grid that VTK cuts
VALUES, MOVES = "values", "moves"


@attrs.frozen
class Choice:
    """What the user asks to see: a mesh and the values on it."""

    size: str
    field: str
    step: int
    layers: tuple[bool, bool] = (True, True)  # the inner one, the outer one
    cut: float | None = None  # only x up to here, in mm

    @property
    def is_whole(self) -> bool:
        return all(self.layers) and self.cut is None


@attrs.frozen(eq=False)
class Shape:
    """A mesh that holds what `choice` asks for; without a mesh, all the layers are hidden."""

    choice: Choice
    mesh: cui.Mesh | None


@attrs.frozen(eq=False)
class Outside:
    """The outside of a whole pipe, without values, and the node of the part at each point of it."""

    mesh: cui.Mesh
    nodes: NDArray[np.int64]


def field_name(size: str, field: str, step: int) -> str:
    """Get the name of a mesh's field: the legend's title, as its ticks leave the limits out."""
    low, high = get_limits(size, field)
    return f"{field}, step {step}: {low:.2f} to {high:.2f} over all the steps"


def moves_name(step: int) -> str:
    """Get the name of the field that deforms a mesh."""
    return f"Displacements, step {step}"


@cache
def get_part(size: str) -> Part:
    return build(size)


@cache
def get_limits(size: str, field: str) -> tuple[float, float]:
    return get_part(size).limits(field)


@cache
def get_outside(size: str) -> Outside:
    part = get_part(size)
    outside = _outside(_grid(part, part.cells))
    nodes = vtk_to_numpy(outside.GetPointData().GetArray("vtkOriginalPointIds"))
    return Outside(_mesh(outside), nodes)


@lru_cache(maxsize=16)
def get_whole_pipe(size: str, field: str, step: int, *, moves: bool) -> cui.Mesh:
    """Get a whole pipe with the values of one step, and its displacements if it `moves`."""
    part, outside = get_part(size), get_outside(size)
    fields = {field_name(size, field, step): part.values(field, step)[outside.nodes]}
    if moves:
        fields[moves_name(step)] = part.displacements(step)[outside.nodes]
    return _with_fields(outside.mesh, fields)


def prepare() -> None:
    """Make what the sessions share, before the first page opens."""
    for size in SIZES:
        get_outside(size)
        for field in FIELDS:
            get_limits(size, field)


def open_pipe(_job: cui.Job[Shape], choice: Choice) -> Shape:
    """Get the outside of a pipe without a layer, or cut, at one step."""
    part = get_part(choice.size)
    is_kept = np.array(choice.layers)[part.groups]
    if not is_kept.any():
        return Shape(choice, None)
    grid = _grid(part, part.cells if is_kept.all() else part.cells[is_kept])
    for name, values in (
        (VALUES, part.values(choice.field, choice.step)),
        (MOVES, part.displacements(choice.step)),
    ):
        array = numpy_to_vtk(values)
        array.SetName(name)
        grid.GetPointData().AddArray(array)
    outside = _outside(grid if choice.cut is None else _cut(grid, choice.cut))
    if outside.GetNumberOfCells() == 0:  # cut at its very edge
        return Shape(choice, None)
    data = outside.GetPointData()
    fields = {
        field_name(choice.size, choice.field, choice.step): vtk_to_numpy(data.GetArray(VALUES)),
        moves_name(choice.step): vtk_to_numpy(data.GetArray(MOVES)),
    }
    return Shape(choice, _with_fields(_mesh(outside), fields))


def _grid(part: Part, cells: NDArray[np.int32]) -> vtkUnstructuredGrid:
    points = vtkPoints()
    points.SetData(numpy_to_vtk(part.points))
    hexahedra = vtkCellArray()
    hexahedra.SetData(cells.shape[1], numpy_to_vtk(cells.ravel()))
    grid = vtkUnstructuredGrid()
    grid.SetPoints(points)
    grid.SetCells(VTK_HEXAHEDRON, hexahedra)
    return grid


def _cut(grid: vtkUnstructuredGrid, position: float) -> vtkUnstructuredGrid:
    """Keep the cells up to x = `position`: the plane goes through those that it meets."""
    plane = vtkPlane()
    plane.SetOrigin(position, 0, 0)
    plane.SetNormal(-1, 0, 0)
    clip = vtkTableBasedClipDataSet()
    clip.SetInputData(grid)
    clip.SetClipFunction(plane)
    clip.Update()
    return clip.GetOutput()


def _outside(grid: vtkDataSet) -> vtkPolyData:
    outside = vtkGeometryFilter()
    outside.SetInputData(grid)
    outside.PassThroughPointIdsOn()
    outside.Update()
    return outside.GetOutput()


def _mesh(outside: vtkPolyData) -> cui.Mesh:
    """Get a mesh of `outside`, then of its sharp edges."""
    sharp = vtkFeatureEdges()
    sharp.SetInputData(outside)
    sharp.ColoringOff()
    sharp.Update()
    pipe = cui.Mesh.from_vtk(outside, fields=[])
    outline = cui.Mesh.from_vtk(sharp.GetOutput(), fields=[])
    return cui.Mesh(
        np.concatenate([pipe.points, outline.points]),
        {**pipe.cells, cui.CellType.LINE: outline.cells[cui.CellType.LINE] + len(pipe.points)},
        {PIPE: np.arange(pipe.cell_count)},
    )


def _with_fields(mesh: cui.Mesh, fields: dict[str, NDArray[np.float32]]) -> cui.Mesh:
    """Get `mesh` with `fields` on the pipe's points: no value colors nor moves its sharp edges."""

    def on_all(values: NDArray[np.float32]) -> cui.MeshField:
        shape = (len(mesh.points) - len(values), *values.shape[1:])
        none = np.full(shape, np.nan, dtype=values.dtype)
        return cui.MeshField(np.concatenate([values, none]), on=cui.FieldLocation.POINTS)

    return mesh.with_fields({name: on_all(values) for name, values in fields.items()})
