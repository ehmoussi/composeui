"""A mesh of 3D cells and of the 2D cells of their skin, as a MED file holds them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from composeui.core.view import CellType, FieldLocation, Mesh, MeshField

if TYPE_CHECKING:
    from collections.abc import Mapping


def skinned_cubes() -> Mesh:
    """Get two cubes side by side along x, cells 0 and 1, the 10 quads of their skin, and a line.

    The groups are "block", "right" (the cube of the larger x) and "skin", whose first 5 quads
    are the left cube's. The fields, on the cells and on their corners, have 1 on the left cube,
    no value on the right one, 3 on the skin and 2 on the line.
    """
    nan = float("nan")
    points = [(x, y, z) for x in range(3) for y in range(2) for z in range(2)]
    sides = [
        [
            (first, first + 4, first + 5, first + 1),
            (first + 2, first + 3, first + 7, first + 6),
            (first, first + 2, first + 6, first + 4),
            (first + 1, first + 5, first + 7, first + 3),
        ]
        for first in (0, 4)
    ]
    skin: list[tuple[int, ...]] = [(0, 1, 3, 2), *sides[0], (8, 10, 11, 9), *sides[1]]
    cells: Mapping[CellType, list[tuple[int, ...]]] = {
        CellType.HEXAHEDRON: [(0, 4, 6, 2, 1, 5, 7, 3), (4, 8, 10, 6, 5, 9, 11, 7)],
        CellType.QUAD: skin,
        CellType.LINE: [(0, 4)],
    }
    return Mesh(
        points,
        cells,
        {"block": [0, 1], "right": [1], "skin": range(2, 12)},
        {
            "Cell": MeshField([1, nan, *[3] * 10, 2], on=FieldLocation.CELLS),
            "Corner": MeshField([1] * 8 + [nan] * 8 + [3] * 40 + [2] * 2, on=FieldLocation.CORNERS),
        },
    )
