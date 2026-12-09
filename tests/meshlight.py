"""The shades of the sides of a box that a mesh view's lamp lights, seen from the iso side."""

from __future__ import annotations

import math

from composeui.core._views.meshes import MESH_AMBIENT, MESH_LIGHT_POSITION


def iso_shares() -> list[float]:
    """Get the share of its color that each side seen from the iso side shows, from the darkest.

    A face shows the ambient share, and the rest by the cosine of its angle with the lamp, which
    stands right, up and toward the viewer of the camera (VTK's camera light).
    """
    toward = [1 / math.sqrt(3), -1 / math.sqrt(3), 1 / math.sqrt(3)]
    right = [1 / math.sqrt(2), 1 / math.sqrt(2), 0.0]  # across the sight and +z, up on screen
    up = [
        toward[1] * right[2] - toward[2] * right[1],
        toward[2] * right[0] - toward[0] * right[2],
        toward[0] * right[1] - toward[1] * right[0],
    ]
    x, y, z = MESH_LIGHT_POSITION
    lamp = [x * r + y * u + z * t for r, u, t in zip(right, up, toward)]
    length = math.hypot(*lamp)
    # the sides +x, -y and +z, which the camera sees from +x, -y, +z
    cosines = [lamp[0] / length, -lamp[1] / length, lamp[2] / length]
    return sorted(MESH_AMBIENT + (1 - MESH_AMBIENT) * max(0.0, cosine) for cosine in cosines)
