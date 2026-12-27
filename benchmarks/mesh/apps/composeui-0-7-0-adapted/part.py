"""The pipe that the apps show: a mesh of hexahedra, with its stresses and its displacements.

A thick pipe holds a pressure, and bends. The values come from two exact solutions of elasticity,
added together: the formulas of Lamé for the pressure, with closed ends, and pure bending. They are
not the result of a finite element computation. No section is clamped: the pipe swells everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from numpy.typing import NDArray

#: for each size, the number of hexahedra across the wall, around the pipe, and along it. The number
#: around is a multiple of 4, so that nodes lie on the plane x = 0.
SIZES = {"Small": (2, 84, 60), "Medium": (4, 176, 142), "Large": (10, 376, 266)}
FIELDS = ("Von Mises stress (MPa)", "Axial stress (MPa)", "Displacement (mm)")
GROUPS = ("Inner layer", "Outer layer")
LAST_STEP = 20

INNER_RADIUS, OUTER_RADIUS, LENGTH = 60.0, 80.0, 400.0  # mm
YOUNG, POISSON = 210_000.0, 0.3  # MPa, for steel
PRESSURE = 50.0  # MPa, inside, at the last step
BENDING = 100.0  # MPa, the axial stress of the bending at the top of the pipe, at the last step

_AXIAL = PRESSURE * INNER_RADIUS**2 / (OUTER_RADIUS**2 - INNER_RADIUS**2)
_CURVATURE = BENDING / (YOUNG * OUTER_RADIUS)


@dataclass(frozen=True, eq=False)
class Part:
    """A mesh, with its values. Its arrays are read-only: sessions can share them."""

    points: NDArray[np.float32]  # x, y (upward) and z (the pipe's axis) of each node, in mm
    cells: NDArray[np.int32]  # the 8 nodes of each hexahedron, in VTK's order
    groups: NDArray[np.int8]  # for each cell, its index in `GROUPS`

    def values(self, field: str, step: int) -> NDArray[np.float32]:
        """Get the value of `field` at each node, for a step from 0 to `LAST_STEP`.

        At the step 0, nothing loads the pipe: each value is 0.
        """
        if field == FIELDS[2]:
            length: NDArray[np.float32] = np.linalg.norm(self.displacements(step), axis=1)
            return length
        pressure, bending = _loads(step)
        x, y, _ = self.points.astype(np.float64).T
        lame = _AXIAL * OUTER_RADIUS**2 / (x**2 + y**2)
        axial: NDArray[np.float64] = pressure * _AXIAL + bending * BENDING * y / OUTER_RADIUS
        if field == FIELDS[1]:
            return axial.astype(np.float32)
        if field == FIELDS[0]:
            radial, hoop = pressure * (_AXIAL - lame), pressure * (_AXIAL + lame)
            squares = (radial - hoop) ** 2 + (hoop - axial) ** 2 + (axial - radial) ** 2
            von_mises: NDArray[np.float64] = np.sqrt(squares / 2)
            return von_mises.astype(np.float32)
        raise ValueError(field)

    def displacements(self, step: int) -> NDArray[np.float32]:
        """Get the displacement of each node along x, y and z, in mm.

        Its length is the field "Displacement (mm)". It is small: multiply it to see it.
        """
        pressure, bending = _loads(step)
        curvature = bending * _CURVATURE
        x, y, z = self.points.astype(np.float64).T
        lame = _AXIAL * OUTER_RADIUS**2 / (x**2 + y**2)
        swelling = pressure * ((1 - 2 * POISSON) * _AXIAL + (1 + POISSON) * lame) / YOUNG
        stretch = pressure * (1 - 2 * POISSON) * _AXIAL / YOUNG
        return np.column_stack(
            [
                swelling * x - POISSON * curvature * x * y,
                swelling * y - curvature / 2 * (z**2 + POISSON * (y**2 - x**2)),
                stretch * z + curvature * y * z,
            ]
        ).astype(np.float32)

    def limits(self, field: str) -> tuple[float, float]:
        """Get the lowest and the highest value of `field` over all the steps."""
        steps = [self.values(field, step) for step in range(LAST_STEP + 1)]
        return float(min(step.min() for step in steps)), float(max(step.max() for step in steps))


def _loads(step: int) -> tuple[float, float]:
    """Get the shares of the pressure and of the bending: the pressure comes first."""
    share = step / LAST_STEP
    return share**0.5, share


def build(size: str) -> Part:
    """Build the pipe of a size of `SIZES`."""
    across, around, along = SIZES[size]
    radii = np.linspace(INNER_RADIUS, OUTER_RADIUS, across + 1)
    angles = 2 * np.pi * np.arange(around) / around
    ring = np.column_stack(
        [np.outer(np.cos(angles), radii).ravel(), np.outer(np.sin(angles), radii).ravel()]
    )
    ring = np.round(ring, 9) + 0.0  # exactly 0 on the axes, where a cosine gives 1e-14
    depths = np.linspace(0, LENGTH, along + 1)
    points = np.column_stack([np.tile(ring, (along + 1, 1)), np.repeat(depths, len(ring))])

    angle, radius = (index.ravel() for index in np.indices((around, across)))
    here, after = angle * (across + 1) + radius, (angle + 1) % around * (across + 1) + radius
    square = np.column_stack([here, here + 1, after + 1, after])
    start = np.arange(along)[:, None, None] * len(ring)
    cells = np.concatenate([square + start, square + start + len(ring)], axis=2).reshape(-1, 8)
    arrays = (
        points.astype(np.float32),
        cells.astype(np.int32),
        np.tile(radius >= across // 2, along).astype(np.int8),
    )
    for array in arrays:
        array.setflags(write=False)
    return Part(*arrays)
