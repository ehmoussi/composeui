"""Write the results that the heat sink results example opens, as VTU files.

``uv run python scripts/heat_sink_results.py`` solves the heat sinks of 12 and 24 fins with
``src/examples/heatsink/thermal.py``, computes how each one expands, and writes
``heat-sink-12-fins.vtu`` and ``heat-sink-24-fins.vtu`` beside the example. Each file holds the
section repeated along the depth: the temperature and the displacement of its points, the von Mises
stress at the 8 corners of each hexahedron, as a solver's field on each cell's nodes, and an array
of 0s and 1s for each group of cells. VTK has no field on the cells' corners: the stress is an
array of the cells with a component per corner, NaN for the quads of the heated face.

The section expands freely, in plane strain with the depth free to grow by the mean expansion.
The finite elements give the exact displacement for a uniform temperature.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import attrs
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import (
    VTK_HEXAHEDRON,
    VTK_QUAD,
    vtkCellArray,
    vtkUnstructuredGrid,
)
from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridWriter

from examples.heatsink import thermal
from examples.heatsink.results import STRESS

EXPANSION, POISSON, YOUNG = 23e-6, 0.33, 69e3  # of aluminium: per °C, a ratio, and MPa
#: a quad's corners, counterclockwise from the lowest left, as their natural coordinates
SIGNS = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])
LAYERS = 10  # cells along the depth
FOLDER = Path(thermal.__file__).parent


@attrs.frozen
class Section:
    """The section's points and quads, and what the points have."""

    points: Any  # x and z, in mm
    quads: Any  # each one's points, counterclockwise from the lowest left
    fins: Any  # each quad's fin, from 1; 0 for the base
    heated: Any  # whether each quad is over the heat source
    temperatures: Any  # °C


def section(sink: thermal.HeatSink) -> Section:
    solution = thermal.solve(sink)
    metal = ~np.isnan(solution.temperatures)
    # a point's temperature: the mean of the rectangles around it
    around = np.pad(solution.temperatures, 1, constant_values=np.nan)
    around = np.stack([around[1:, 1:], around[1:, :-1], around[:-1, 1:], around[:-1, :-1]])
    count = (~np.isnan(around)).sum(axis=0)
    kept = count > 0
    temperatures = np.nansum(around, axis=0)[kept] / count[kept]
    numbers = np.cumsum(kept).reshape(kept.shape) - 1
    x, z = np.meshgrid(solution.x, solution.y)
    row, column = np.nonzero(metal)
    corners = [(0, 0), (0, 1), (1, 1), (1, 0)]
    middle = (solution.x[column] + solution.x[column + 1]) / 2
    fin = 1 + (middle / sink.width * sink.fin_count).astype(int)
    return Section(
        points=np.column_stack([x[kept], z[kept]]),
        quads=np.column_stack([numbers[row + up, column + right] for up, right in corners]),
        fins=np.where(solution.y[row] < sink.base_thickness - 1e-9, 0, fin),
        heated=(row == 0) & (abs(middle - sink.width / 2) < sink.source_width / 2),
        temperatures=temperatures,
    )


def _stiffness() -> Any:
    """Get the plane strain's stiffness, over `YOUNG / ((1 + POISSON) * (1 - 2 * POISSON))`."""
    stiffness = np.diag([1 - POISSON, 1 - POISSON, (1 - 2 * POISSON) / 2])
    stiffness[0, 1] = stiffness[1, 0] = POISSON
    return stiffness


def _strains(size: Any, at: Any) -> Any:
    """Get each quad's strains (x, z and shear) from its corners' displacements, at `at`."""
    slopes = SIGNS * (1 + SIGNS * at)[:, ::-1] / 2 / size[:, None]
    strains = np.zeros((len(size), 3, 8))
    strains[:, 0, ::2] = strains[:, 2, 1::2] = slopes[:, :, 0]
    strains[:, 1, 1::2] = strains[:, 2, ::2] = slopes[:, :, 1]
    return strains


def expand(part: Section, reference: float) -> tuple[Any, float]:
    """Get the displacement of the section's points, in mm, and the strain along the depth."""
    rise = part.temperatures - reference
    size = np.ptp(part.points[part.quads], axis=1)  # each quad's width and height
    area = size.prod(axis=1)
    along = EXPANSION * (rise[part.quads].mean(axis=1) * area).sum() / area.sum()
    stiffness = _stiffness()
    matrices, forces = np.zeros((len(area), 8, 8)), np.zeros((len(area), 8))
    for gauss in SIGNS / np.sqrt(3):
        shape = (1 + SIGNS * gauss).prod(axis=1) / 4
        strains = _strains(size, gauss)
        free = (1 + POISSON) * EXPANSION * rise[part.quads] @ shape - POISSON * along
        weighted = np.swapaxes(strains, 1, 2) @ stiffness * area[:, None, None] / 4
        matrices += weighted @ strains
        forces += weighted[:, :, :2].sum(axis=2) * free[:, None]
    unknowns = np.stack([2 * part.quads, 2 * part.quads + 1], axis=2).reshape(-1, 8)
    rows, columns = np.repeat(unknowns, 8, axis=1), np.tile(unknowns, 8)
    count = 2 * len(part.points)
    entries = np.bincount((rows * count + columns).ravel(), matrices.ravel(), count**2)
    matrix = entries.reshape(count, count)
    force = np.bincount(unknowns.ravel(), forces.ravel(), count)
    # held at the middle of the underside, and kept from turning by the point above it
    x, z = part.points.T
    axis = np.nonzero(np.isclose(x, x.max() / 2))[0]
    low, above = axis[np.argsort(z[axis])[:2]]
    moved = np.setdiff1d(np.arange(count), [2 * low, 2 * low + 1, 2 * above])
    displacement = np.zeros(count)
    displacement[moved] = np.linalg.solve(matrix[np.ix_(moved, moved)], force[moved])
    return displacement.reshape(-1, 2), along


def stress(part: Section, reference: float, displacement: Any, along: float) -> Any:
    """Get the von Mises stress at each quad's corners, in MPa: a row per quad."""
    rise = part.temperatures[part.quads] - reference  # a row per quad, a column per corner
    size = np.ptp(part.points[part.quads], axis=1)
    moved = displacement[part.quads].reshape(-1, 8)  # each corner's x and z in turn
    scale = YOUNG / ((1 + POISSON) * (1 - 2 * POISSON))
    corners = []
    for corner, at in enumerate(SIGNS):
        strain = (_strains(size, at) @ moved[:, :, None])[:, :, 0]
        strain[:, :2] -= ((1 + POISSON) * EXPANSION * rise[:, corner] - POISSON * along)[:, None]
        x, z, shear = (scale * strain @ _stiffness()).T
        # along the depth, which grows by `along`
        y = YOUNG * (along - EXPANSION * rise[:, corner]) + POISSON * (x + z)
        corners.append(np.sqrt(((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2 + 3 * shear**2))
    return np.column_stack(corners)


def grid(sink: thermal.HeatSink) -> vtkUnstructuredGrid:
    """Get the heat sink in 3D: x across the fins, y along them, z up."""
    part = section(sink)
    moved, along = expand(part, sink.air_temperature)
    stresses = stress(part, sink.air_temperature, moved, along)
    count, layers = len(part.points), np.arange(LAYERS)[:, None, None]
    y = np.repeat(np.linspace(0, sink.depth, LAYERS + 1), count)
    x, z = np.tile(part.points, (LAYERS + 1, 1)).T
    across, up = np.tile(moved, (LAYERS + 1, 1)).T
    hexahedra = np.hstack([part.quads + count, part.quads]) + layers * count
    left, right = part.quads[part.heated, :2].T
    faces = np.column_stack([left, right, right + count, left + count]) + layers * count
    # each hexahedron's fin, then -1 for the faces
    fins = np.concatenate([np.tile(part.fins, LAYERS), np.full(LAYERS * len(left), -1)])
    groups = {"Base": 0, "Heated face": -1}
    groups.update({f"Fin {number}": number for number in range(1, sink.fin_count + 1)})

    sizes = np.repeat([8, 4], [hexahedra.size // 8, faces.size // 4])
    offsets = np.concatenate([[0], np.cumsum(sizes)])
    cells, points, result = vtkCellArray(), vtkPoints(), vtkUnstructuredGrid()
    corners = np.concatenate([hexahedra.ravel(), faces.ravel()])
    cells.SetData(
        numpy_to_vtkIdTypeArray(offsets, deep=True), numpy_to_vtkIdTypeArray(corners, deep=True)
    )
    points.SetData(_array("Points", np.column_stack([x, y, z]), np.float32))
    result.SetPoints(points)
    kinds = np.where(sizes == 8, VTK_HEXAHEDRON, VTK_QUAD)  # noqa: PLR2004 (a hexahedron's points)
    result.SetCells(_array("Kinds", kinds, np.uint8), cells)
    displacement = np.column_stack([across, along * (y - sink.depth / 2), up])
    temperatures = np.tile(part.temperatures, LAYERS + 1)
    result.GetPointData().AddArray(_array("Temperature (°C)", temperatures, np.float32))
    result.GetPointData().AddArray(_array("Displacement (mm)", displacement, np.float32))
    # a hexahedron's corners: its quad on the next layer, then on its own; NaN for the faces
    at_corners = np.tile(np.hstack([stresses, stresses]), (LAYERS, 1))
    at_corners = np.concatenate([at_corners, np.full((LAYERS * len(left), 8), np.nan)])
    result.GetCellData().AddArray(_array(STRESS, at_corners, np.float32))
    for name, number in groups.items():
        result.GetCellData().AddArray(_array(name, fins == number, np.int8))
    return result


def _array(name: str, values: Any, dtype: Any) -> Any:
    array = numpy_to_vtk(np.ascontiguousarray(values, dtype), deep=True)
    array.SetName(name)
    return array


def main() -> None:
    for fin_count in (12, 24):
        writer = vtkXMLUnstructuredGridWriter()
        writer.SetFileName(str(FOLDER / f"heat-sink-{fin_count}-fins.vtu"))
        writer.SetInputData(grid(thermal.HeatSink(fin_count=fin_count)))
        writer.SetCompressorTypeToLZMA()
        writer.EncodeAppendedDataOff()
        writer.Write()


if __name__ == "__main__":
    main()
