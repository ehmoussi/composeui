"""A mesh's checks, its groups, the camera that fits it, and the state of a mesh view."""

from __future__ import annotations

import copy
import json
import math
import pickle
from typing import TYPE_CHECKING, Any

import pytest

from composeui.core.view import (
    CellType,
    MainView,
    Mesh,
    MeshCamera,
    MeshView,
    OtherCells,
    child,
    define_view,
)

if TYPE_CHECKING:
    from pathlib import Path

np = pytest.importorskip("numpy")

#: a unit tetrahedron and the triangle under it
_POINTS = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]


@define_view
class MeshMainView(MainView):
    mesh: MeshView = child(MeshView, title="Block")


_TETRA = Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]})


@define_view
class TetraMainView(MainView):
    mesh: MeshView = child(MeshView, mesh=_TETRA)


@pytest.mark.parametrize(
    ("points", "cells", "groups", "message"),
    [
        ([[0, 0, 0, 0]], {}, {}, "of shape (1, 4)"),
        ([[0, 0, math.inf]], {}, {}, "aren't finite"),
        (_POINTS, {CellType.TRIANGLE: [[0.0, 1.0, 2.0]]}, {}, "give integers"),
        (_POINTS, {CellType.TETRA: [[0, 1, 2]]}, {}, "give (m, 4)"),
        (_POINTS, {CellType.TRIANGLE: [[0, 1, 4]]}, {}, "outside 0 to 3"),
        (_POINTS, {CellType.TRIANGLE: [[-1, 1, 2]]}, {}, "outside 0 to 3"),
        (_POINTS, {CellType.TRIANGLE: [[0, 1, 2]]}, {"": [0]}, "an empty name"),
        (_POINTS, {CellType.TRIANGLE: [[0, 1, 2]]}, {"base": [1]}, "outside 0 to 0"),
        (_POINTS, {CellType.TRIANGLE: [[0, 1, 2]]}, {"base": [0.0]}, "give integers"),
    ],
)
def test_a_mesh_refuses_points_cells_and_groups_it_cannot_draw(
    points: Any, cells: dict[CellType, Any], groups: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message.replace("(", r"\(").replace(")", r"\)")):
        Mesh(points, cells, groups)


def test_a_mesh_numbers_its_cells_across_kinds_and_keeps_its_arrays_from_changes() -> None:
    points = np.array(_POINTS, dtype=np.float64)
    mesh = Mesh(
        points,
        {CellType.TETRA: [[0, 1, 2, 3]], CellType.TRIANGLE: np.array([[0, 1, 2]], np.uint16)},
        {"volume": [0], "base": [1, 1], "both": [1, 0]},
    )
    points[0, 0] = 5
    assert mesh.points[0, 0] == 0
    assert mesh.cell_count == 2
    assert mesh.group_cells(["base"]).tolist() == [1]
    assert mesh.group_cells(["base", "volume", "missing"]).tolist() == [0, 1]
    assert mesh.group_cells(["missing"]).tolist() == []
    assert mesh.groups["both"].tolist() == [0, 1]
    assert mesh.bounds() == (0, 1, 0, 1, 0, 1)
    with pytest.raises(ValueError, match="read-only"):
        mesh.points[0, 0] = 5
    with pytest.raises(ValueError, match="read-only"):
        mesh.cells[CellType.TETRA][0, 0] = 1
    with pytest.raises(TypeError):
        mesh.groups["new"] = np.array([0])  # type: ignore[index]  # ty: ignore[invalid-assignment]


def test_a_mesh_is_shared_by_copies_and_pickled_with_its_arrays() -> None:
    mesh = _TETRA
    assert copy.copy(mesh) is mesh
    assert TetraMainView().mesh.mesh is mesh  # `child` copies the defaults of each view
    restored = pickle.loads(pickle.dumps(mesh))  # noqa: S301 (the test's own bytes)
    assert restored.points.tolist() == mesh.points.tolist()
    assert restored.cells[CellType.TETRA].tolist() == [[0, 1, 2, 3]]
    assert restored.groups["volume"].tolist() == [0]
    assert not restored.points.flags.writeable


def test_a_flat_mesh_lies_in_the_plane_and_an_empty_one_has_no_bounds() -> None:
    flat = Mesh([[0, 0], [2, 0], [0, 1]], {CellType.TRIANGLE: [[0, 1, 2]]})
    assert flat.points.tolist() == [[0, 0, 0], [2, 0, 0], [0, 1, 0]]
    assert flat.bounds() == (0, 2, 0, 1, 0, 0)
    empty = Mesh(np.zeros((0, 3)), {CellType.TRIANGLE: []}, {"nothing": []})
    assert empty.bounds() is None
    assert empty.cells[CellType.TRIANGLE].shape == (0, 3)
    assert empty.group_cells(["nothing"]).tolist() == []


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"position": (0, 0, 0), "focal_point": (0, 0, 0)}, "on its focal point"),
        ({"position": (0, 0, 1), "focal_point": (0, 0, 0), "view_up": (0, 0, 0)}, "direction"),
        ({"position": (0, 0, math.nan), "focal_point": (0, 0, 0)}, "finite"),
        # from above, with the default view_up: along the line it looks on
        ({"position": (1, 1, 5), "focal_point": (1, 1, 0)}, "across it"),
        ({"position": (0, 0, 0), "focal_point": (2, 2, 0), "view_up": (-1, -1, 0)}, "across it"),
    ],
)
def test_a_camera_refuses_a_view_it_cannot_take(arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        MeshCamera(**arguments)


def _corners_seen(camera: MeshCamera, mesh: Mesh) -> bool:
    """Tell whether each point of `mesh` stands in the camera's cone of view."""
    position = np.array(camera.position)
    axis = np.array(camera.focal_point) - position
    axis /= np.linalg.norm(axis)
    rays = mesh.points - position
    angles = np.degrees(np.arccos(rays @ axis / np.linalg.norm(rays, axis=1)))
    return bool((angles <= 15 + 1e-9).all())


def test_the_fitted_camera_sees_the_whole_mesh_from_its_side() -> None:
    block = Mesh([[x, y, z] for x in (0, 4) for y in (1, 2) for z in (-1, 0)], {})
    camera = MeshView.fitted_camera(block)
    assert camera.focal_point == (2, 1.5, -0.5)
    assert _corners_seen(camera, block)
    position = np.array(camera.position) - np.array(camera.focal_point)
    assert (position[0] > 0, position[1] < 0, position[2] > 0) == (True, True, True)
    flat = Mesh([[0, 0], [3, 0], [0, 1]], {})
    flat_camera = MeshView.fitted_camera(flat)
    assert _corners_seen(flat_camera, flat)
    assert flat_camera.position[:2] == flat_camera.focal_point[:2]
    assert flat_camera.position[2] > 0
    assert flat_camera.view_up == (0, 1, 0)
    assert MeshView.fitted_camera(None).focal_point == (0, 0, 0)
    point = Mesh([[1, 1, 1]], {})
    assert MeshView.fitted_camera(point).focal_point == (1, 1, 1)


@pytest.mark.parametrize("automatic", [False, True])
def test_a_mesh_view_state_keeps_its_camera_and_groups_but_not_its_mesh(
    tmp_path: Path, automatic: bool
) -> None:
    original = MeshMainView()
    original.mesh.mesh = Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]})
    camera = MeshCamera(position=(5, 4, 3), focal_point=(0, 0, 0), view_up=(0, 1, 0))
    original.mesh.camera = None if automatic else camera
    original.mesh.shown_groups = ["volume"]
    original.mesh.other_cells = OtherCells.HIDDEN
    original.mesh.edges = False
    original.mesh.height = 600
    path = tmp_path / "mesh.json"
    original.save_state(path)
    saved = json.loads(path.read_text())["views"]["mesh"]
    assert "mesh" not in saved
    restored = MeshMainView()
    restored.load_state(path)
    assert restored.mesh.camera == (None if automatic else camera)
    assert restored.mesh.shown_groups == ["volume"]
    assert restored.mesh.other_cells is OtherCells.HIDDEN
    assert restored.mesh.mesh is None
    assert restored.mesh.edges
    assert restored.mesh.height == 400
