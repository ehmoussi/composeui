"""Places of a mesh view that the user points at, and what each backend must find there."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import attrs
import numpy as np

from composeui.core.view import (
    CameraPreset,
    CellType,
    FieldLocation,
    Mesh,
    MeshCamera,
    MeshField,
    MeshPick,
    MeshView,
    OtherCells,
)
from tests.skinnedmesh import skinned_cubes

if TYPE_CHECKING:
    from collections.abc import Sequence


def on_screen(
    camera: MeshCamera, width: float, height: float, point: Sequence[float]
) -> tuple[float, float]:
    """Get where `camera` shows a point in a view of this size, from its top left corner."""
    position = np.array(camera.position)
    sight = np.array(camera.focal_point) - position
    sight /= np.linalg.norm(sight)
    right = np.cross(sight, camera.view_up)
    right /= np.linalg.norm(right)
    up = np.cross(right, sight)
    ray = np.array(point) - position
    # VTK's 30 degrees, top to bottom: half the height at a slope of tan(15)
    scale = height / 2 / math.tan(math.radians(15)) / float(ray @ sight)
    return width / 2 + float(ray @ right) * scale, height / 2 - float(ray @ up) * scale


def pair() -> Mesh:
    """Get two unit cubes along x, from x = 0, in the groups "left" and "right".

    The point (x, y, z) has the number 4x + 2y + z. The field "Shift" moves the points along x by
    their z.
    """
    points = [(x, y, z) for x in range(3) for y in range(2) for z in range(2)]
    return Mesh(
        points,
        {CellType.HEXAHEDRON: [[0, 4, 6, 2, 1, 5, 7, 3], [4, 8, 10, 6, 5, 9, 11, 7]]},
        {"left": [0], "right": [1], "both": [0, 1]},
        {"Shift": MeshField([(z, 0, 0) for _x, _y, z in points], on=FieldLocation.POINTS)},
    )


def _kite() -> Mesh:
    """Get a flat quad whose last point is near its other half."""
    return Mesh([(0, 0, 0), (2, -4, 0), (4, 0, 0), (2, 1, 0)], {CellType.QUAD: [[0, 1, 2, 3]]})


def _plate(depth: float) -> Mesh:
    """Get a flat square seen from above, cell 1, and a line across it, cell 0, at `depth`."""
    corners = [(0, 0, 0), (4, 0, 0), (4, 4, 0), (0, 4, 0)]
    return Mesh(
        [*corners, (1, 2, -depth), (3, 2, -depth)],
        {CellType.LINE: [[4, 5]], CellType.QUAD: [[0, 1, 2, 3]]},
    )


@attrs.frozen
class PickCase:
    """A place of a mesh view, and what the user picks there; None: nothing."""

    mesh: Mesh
    #: a point of space that the view shows at the place
    target: tuple[float, float, float]
    expected: MeshPick | None
    #: how far the place is from the target on the screen, in pixels
    offset: tuple[int, int] = (0, 0)
    options: dict[str, Any] = attrs.field(factory=dict)

    def view(self) -> MeshView:
        """Get a view of the case's mesh."""
        view = MeshView(title="Mesh", **self.options)
        view.mesh = self.mesh
        return view


_LEFT = {"shown_groups": ["left"]}

#: seen from +x, -y and +z: a cube shows its faces at the largest x, at y = 0 and at z = 1
PICK_CASES = {
    "face": PickCase(pair(), (1.8, 0, 0.9), MeshPick(1, 9, None, ("right", "both"))),
    "beside": PickCase(pair(), (1.8, 0, 0.9), None, (400, 0)),
    "point-of-the-other-half": PickCase(_kite(), (2, -0.5, 0), MeshPick(0, 3, None, ())),
    "group": PickCase(
        pair(),
        (1.8, 0, 0.9),
        MeshPick(1, 9, "right", ("right", "both")),
        options={"shown_groups": ["left", "right"]},
    ),
    # the right cube, in front, is see-through
    "group-behind-others": PickCase(
        pair(), (1, 0.3, 0.6), MeshPick(0, 5, "left", ("left", "both")), options=_LEFT
    ),
    "others-alone": PickCase(
        pair(), (1.9, 0, 0.1), MeshPick(1, 8, None, ("right", "both")), options=_LEFT
    ),
    "opaque-others-in-front": PickCase(
        pair(),
        (1, 0.3, 0.6),
        MeshPick(1, 5, None, ("right", "both")),
        options={**_LEFT, "other_cells": OtherCells.SHOWN},
    ),
    "hidden-others": PickCase(
        pair(), (1.9, 0, 0.1), None, options={**_LEFT, "other_cells": OtherCells.HIDDEN}
    ),
    # a 2D cell on the face of a 3D one, drawn apart: at the same depth
    "group-on-others": PickCase(
        skinned_cubes(),
        (1.8, 0, 0.1),
        MeshPick(8, 8, "skin", ("skin",)),
        options={"shown_groups": ["skin"], "other_cells": OtherCells.SHOWN},
    ),
    "deformed": PickCase(
        pair(),
        (3.6, 0, 0.9),
        MeshPick(1, 9, None, ("right", "both")),
        options={"deformation": "Shift", "deformation_scale": 2},
    ),
    "line-beside-the-mesh": PickCase(
        skinned_cubes(), (0.3, 0, 0), MeshPick(12, 0, None, ()), (0, 3)
    ),
    "line-on-the-mesh": PickCase(skinned_cubes(), (0.3, 0, 0), MeshPick(12, 0, None, ()), (0, -3)),
    "far-from-the-line": PickCase(
        skinned_cubes(), (0.3, 0, 0), MeshPick(3, 0, None, ("skin",)), (0, -12)
    ),
    "line-on-a-face": PickCase(_plate(0), (1.2, 2, 0), MeshPick(0, 4, None, ())),
    "line-behind-a-face": PickCase(_plate(0.02), (1.2, 2, 0), MeshPick(1, 0, None, ())),
    # the line ends behind the camera
    "line-past-the-camera": PickCase(
        Mesh([(0, 0, 0), (0, 0, 9)], {CellType.LINE: [[0, 1]]}, {"beam": [0]}),
        (0, 0, 1),
        MeshPick(0, 0, "beam", ("beam",)),
        options={
            "shown_groups": ["beam"],
            "camera": MeshCamera(position=(0.1, -3, 4), focal_point=(0, 0, 0)),
        },
    ),
    "from-above": PickCase(
        pair(),
        (0.2, 0.9, 1),
        MeshPick(0, 3, None, ("left", "both")),
        options={"camera": CameraPreset.TOP},
    ),
}
