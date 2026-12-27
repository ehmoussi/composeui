"""What a page draws of the pipe: the outside of the hexahedra that the user keeps, made by VTK."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import mutable, vtkPoints
from vtkmodules.vtkCommonDataModel import (
    VTK_HEXAHEDRON,
    vtkCellArray,
    vtkGenericCell,
    vtkPlane,
    vtkStaticCellLocator,
    vtkUnstructuredGrid,
)
from vtkmodules.vtkFiltersCore import vtkExtractEdges, vtkFeatureEdges, vtkTriangleFilter
from vtkmodules.vtkFiltersGeneral import vtkTableBasedClipDataSet
from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter

if TYPE_CHECKING:
    from numpy.typing import NDArray
    from vtkmodules.vtkCommonDataModel import vtkPolyData

    from part import Part

NODE = "node"
FEATURE_ANGLE = 30.0
ON_PLANE = 1e-3  # mm


@dataclass(frozen=True, eq=False)
class Surface:
    """The outside of a set of hexahedra, whole or cut by a plane."""

    points: NDArray[np.float32]
    triangles: NDArray[np.uint32]
    edges: NDArray[np.uint32]
    """The two points of each edge of the hexahedra: a triangulated face has one side more."""
    outline: NDArray[np.float32]
    """The two ends of each sharp edge, one after the other."""
    nodes: NDArray[np.int64]
    """For each point, its node in the part. The points of a cut have none: see `corners`."""
    cut: NDArray[np.intp]
    """The points that the cut makes inside a hexahedron."""
    corners: NDArray[np.int64]
    weights: NDArray[np.float32]
    """For each point of `cut`, the 8 nodes of its hexahedron, and their share in its value."""

    def pick(self, values: NDArray[np.float32]) -> NDArray[np.float32]:
        """Get the values at the points of the surface, from those at the nodes of the part."""
        picked = values[self.nodes]
        if len(self.cut):
            picked[self.cut] = np.einsum("pc...,pc->p...", values[self.corners], self.weights)
        return picked


EMPTY = Surface(
    points=np.empty((0, 3), np.float32),
    triangles=np.empty(0, np.uint32),
    edges=np.empty(0, np.uint32),
    outline=np.empty((0, 3), np.float32),
    nodes=np.empty(0, np.int64),
    cut=np.empty(0, np.intp),
    corners=np.empty((0, 8), np.int64),
    weights=np.empty((0, 8), np.float32),
)


def extract_surface(part: Part, groups: list[int], cut: float | None) -> Surface:
    """Get the outside of the hexahedra of `groups`, where x <= `cut` when there is a cut."""
    kept = np.isin(part.groups, groups)
    crossed = np.zeros_like(kept)
    if cut is not None:
        x = part.points[part.cells, 0]
        kept &= x.min(axis=1) < cut - ON_PLANE
        crossed = kept & (x.max(axis=1) > cut + ON_PLANE)
    outside = vtkGeometryFilter()
    if crossed.any():
        plane = vtkPlane(origin=(cut, 0, 0), normal=(1, 0, 0))
        clip = vtkTableBasedClipDataSet(clip_function=plane, inside_out=True)
        clip.SetInputData(_make_grid(part, part.cells[kept]))
        outside.SetInputConnection(clip.GetOutputPort())
    else:
        outside.SetInputData(_make_grid(part, part.cells[kept]))
    outside.Update()
    faces = outside.GetOutput()
    if not faces.GetNumberOfPoints():
        return EMPTY

    points = vtk_to_numpy(faces.GetPoints().GetData()).astype(np.float32)
    nodes = vtk_to_numpy(faces.GetPointData().GetArray(NODE)).astype(np.int64)
    on_cut = np.empty(0, dtype=np.intp)
    corners, weights = np.empty((0, 8), dtype=np.int64), np.empty((0, 8), dtype=np.float32)
    if crossed.any():
        on_cut = np.flatnonzero(np.abs(points[:, 0] - cut) < ON_PLANE)
        corners, weights = _locate(part, part.cells[crossed], points[on_cut])

    triangulate = vtkTriangleFilter(input_data=faces)
    triangulate.Update()
    triangles = vtk_to_numpy(triangulate.GetOutput().GetPolys().GetConnectivityArray())
    edges = vtkExtractEdges(input_data=faces, use_all_points=True)
    edges.Update()
    return Surface(
        points,
        triangles.astype(np.uint32),
        vtk_to_numpy(edges.GetOutput().GetLines().GetConnectivityArray()).astype(np.uint32),
        _find_outline(faces),
        nodes,
        on_cut,
        corners,
        weights,
    )


def _make_grid(part: Part, cells: NDArray[np.int32]) -> vtkUnstructuredGrid:
    connections = vtkCellArray()
    starts = np.arange(0, cells.size + 1, 8, dtype=np.int32)
    connections.SetData(numpy_to_vtk(starts), numpy_to_vtk(cells.ravel()))
    points = vtkPoints()
    points.SetData(numpy_to_vtk(part.points))
    grid = vtkUnstructuredGrid()
    grid.SetPoints(points)
    grid.SetCells(VTK_HEXAHEDRON, connections)
    # as numbers with decimals, which keep each node exactly where the clip only copies it
    nodes = numpy_to_vtk(np.arange(len(part.points), dtype=np.float64), deep=True)
    nodes.SetName(NODE)
    grid.GetPointData().AddArray(nodes)
    return grid


def _locate(
    part: Part, cells: NDArray[np.int32], points: NDArray[np.float32]
) -> tuple[NDArray[np.int64], NDArray[np.float32]]:
    """Get the nodes of the hexahedron that holds each point, and VTK's weights to interpolate."""
    locator = vtkStaticCellLocator()
    locator.SetDataSet(_make_grid(part, cells))
    locator.BuildLocator()
    cell, place, shares = vtkGenericCell(), [0.0] * 3, [0.0] * 8
    corners, weights = np.empty((len(points), 8), np.int64), np.empty((len(points), 8), np.float32)
    for index, point in enumerate(points.tolist()):
        found = locator.FindCell(point, ON_PLANE**2, cell, mutable(0), place, shares)
        corners[index], weights[index] = cells[found], shares
        if found < 0:
            message = f"no hexahedron holds the point {point}"
            raise ValueError(message)
    return corners, weights


def _find_outline(faces: vtkPolyData) -> NDArray[np.float32]:
    features = vtkFeatureEdges(
        input_data=faces,
        feature_angle=FEATURE_ANGLE,
        boundary_edges=False,
        non_manifold_edges=False,
        manifold_edges=False,
    )
    features.Update()
    lines = features.GetOutput()
    if not lines.GetNumberOfLines():
        return np.empty((0, 3), dtype=np.float32)
    ends = vtk_to_numpy(lines.GetLines().GetConnectivityArray())
    points: NDArray[np.float32] = vtk_to_numpy(lines.GetPoints().GetData())[ends]
    return points
