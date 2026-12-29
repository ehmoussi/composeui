"""A mesh's checks, its groups, its fields, its surface, the camera that fits it, a view's state."""

from __future__ import annotations

import copy
import json
import math
import pickle
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Union, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from composeui.core._views import meshes
from composeui.core._views.meshes import (
    MESH_BAND_ENTRIES,
    MeshHoverText,
    MeshMove,
    MeshSpot,
    cells_outside,
    corner_numbers,
    field_coloring,
    has_same_cells,
    mesh_displacement,
    mesh_fit,
    mesh_surfaces,
    mesh_table,
)
from composeui.core.colorscale import ColorScale, LogSpacing
from composeui.core.translation import T
from composeui.core.view import (
    CameraPreset,
    CameraSide,
    CellType,
    FieldLocation,
    MainView,
    Mesh,
    MeshCamera,
    MeshField,
    MeshView,
    OtherCells,
    UndeformedEdges,
    UndeformedSurface,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from numpy.typing import ArrayLike, NDArray

    from composeui.core._views.meshes import MeshSurface

np = pytest.importorskip("numpy")

from tests.meshpicks import TEXT_CASES  # noqa: E402 (NumPy, which the line above checks)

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


@pytest.mark.parametrize(
    ("values", "names", "message"),
    [
        (["a", "b"], None, "give numbers"),
        (np.zeros((2, 2, 2)), None, r"shape \(2, 2, 2\)"),
        (np.zeros((2, 0)), None, r"shape \(2, 0\)"),
        ([0.0, math.inf], None, "infinite"),
        (np.zeros((2, 3)), ["DX", "DY"], "3 components of a field with 2 names"),
    ],
)
def test_a_field_refuses_values_it_cannot_color_by(
    values: Any, names: Optional[list[str]], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MeshField(values, on=FieldLocation.POINTS, component_names=names)


@pytest.mark.parametrize(
    ("fields", "error", "message"),
    [
        (
            {"t": MeshField([1.0, 2.0], on=FieldLocation.POINTS)},
            ValueError,
            "on the mesh's 4 points",
        ),
        ({"t": MeshField([1.0, 2.0], on=FieldLocation.CELLS)}, ValueError, "on the mesh's 1 cells"),
        # a value per corner of each cell: 4 for a tetrahedron
        (
            {"t": MeshField([1.0, 2.0, 3.0], on=FieldLocation.CORNERS)},
            ValueError,
            "of 3 values on the mesh's 4 cell corners",
        ),
        ({"": MeshField([1.0], on=FieldLocation.CELLS)}, ValueError, "an empty name"),
        ({"t": [1.0]}, TypeError, "give a MeshField"),
    ],
)
def test_a_mesh_refuses_a_field_of_another_count_of_points_cells_or_corners(
    fields: dict[str, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, fields=fields)


@pytest.mark.parametrize(
    ("shape", "names"),
    [
        ((4,), ("0",)),
        ((4, 2), ("X", "Y")),
        ((4, 3), ("X", "Y", "Z")),
        ((4, 4), ("0", "1", "2", "3")),
    ],
)
def test_a_field_names_its_components_by_axis_for_2_or_3_and_by_number_otherwise(
    shape: tuple[int, ...], names: tuple[str, ...]
) -> None:
    field = MeshField(np.zeros(shape, dtype=np.int32), on=FieldLocation.POINTS)
    assert field.component_names == names
    assert field.values.dtype == np.float64


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("float32", "float32"),
        (">f4", "float32"),  # a file's, in the other byte order than most computers'
        ("float16", "float64"),
        ("float64", "float64"),
        ("int32", "float64"),
    ],
)
def test_a_field_keeps_float32_values_and_makes_the_others_float64(given: str, kept: str) -> None:
    field = MeshField(np.array([0, 1, 2, 3], dtype=given), on=FieldLocation.POINTS)
    assert field.values.dtype == np.dtype(kept)
    assert field.values.tolist() == [0, 1, 2, 3]


@pytest.mark.parametrize("component", [None, 0])
@pytest.mark.parametrize("size", [1.0, 1e25])  # 1e25 squared is past the largest float32
def test_a_float32_field_colors_as_the_same_values_in_float64(
    component: Optional[int], size: float
) -> None:
    values = np.array([[0.1, 0.7], [0.3, 0.9], [np.nan, 0.2], [1.1, 0.6]], np.float32) * size
    values = values.astype(np.float32)
    single, double = (
        field_coloring(_with_field("u", kind_values), "u", component, None, ColorScale.sequential())
        for kind_values in (values, values.astype(np.float64))
    )
    assert single is not None
    assert double is not None
    assert (single.low, single.high) == (double.low, double.high)
    np.testing.assert_array_equal(single.positions, double.positions)


def test_a_field_copies_its_values_and_keeps_them_from_changes() -> None:
    values = np.array([1.0, 2.0, np.nan, 4.0])
    field = MeshField(values, on=FieldLocation.POINTS)
    values[0] = 9
    assert field.values[0] == 1
    assert copy.copy(field) is field
    assert copy.deepcopy(field) is field
    with pytest.raises(ValueError, match="read-only"):
        field.values[0] = 5


def test_a_mesh_is_shared_by_copies_and_pickled_with_its_arrays() -> None:
    mesh = _TETRA
    assert copy.copy(mesh) is mesh
    assert TetraMainView().mesh.mesh is mesh  # `child` copies the defaults of each view
    restored = pickle.loads(pickle.dumps(mesh))  # noqa: S301 (the test's own bytes)
    assert restored.points.tolist() == mesh.points.tolist()
    assert restored.cells[CellType.TETRA].tolist() == [[0, 1, 2, 3]]
    assert restored.groups["volume"].tolist() == [0]
    assert not restored.points.flags.writeable
    fielded = Mesh(
        _POINTS,
        {CellType.TETRA: [[0, 1, 2, 3]]},
        fields={"u": MeshField(np.eye(4)[:, :2], on=FieldLocation.POINTS, component_names="ab")},
    )
    field = pickle.loads(pickle.dumps(fielded)).fields["u"]  # noqa: S301 (the test's own bytes)
    assert (field.on, field.component_names) == (FieldLocation.POINTS, ("a", "b"))
    assert field.values.tolist() == np.eye(4)[:, :2].tolist()
    assert not field.values.flags.writeable


def _shares_its_shape(mesh: Mesh, other: Mesh) -> bool:
    pairs = [(mesh.points, other.points)]
    pairs += [(mesh.cells[kind], other.cells[kind]) for kind in mesh.cells]
    pairs += [(mesh.groups[name], other.groups[name]) for name in mesh.groups]
    return all(np.shares_memory(array, shared) for array, shared in pairs)


def test_a_mesh_with_other_fields_shares_its_points_cells_and_groups() -> None:
    """They take much more memory than the field that an app adds at each step."""
    heat, cold = (MeshField([value] * 4, on=FieldLocation.POINTS) for value in (1.0, 2.0))
    mesh = Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]}, {"heat": heat})

    both = mesh.with_fields({**mesh.fields, "cold": cold})
    assert dict(both.fields) == {"heat": heat, "cold": cold}
    assert dict(both.with_fields({"cold": cold}).fields) == {"cold": cold}  # these alone
    assert dict(mesh.fields) == {"heat": heat}  # the first one doesn't change
    assert _shares_its_shape(mesh, both)
    assert both.digest == mesh.digest  # the web sends no surface again
    with pytest.raises(ValueError, match="1 values on the mesh's 4 points"):
        mesh.with_fields({"cold": MeshField([2.0], on=FieldLocation.POINTS)})

    # a session on disk that holds both, such as the mesh of the view and the one it comes from
    restored = pickle.loads(pickle.dumps((mesh, both)))  # noqa: S301 (the test's own bytes)
    assert _shares_its_shape(*restored)
    assert [list(each.fields) for each in restored] == [["heat"], ["heat", "cold"]]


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


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"direction": (0, 0, 0)}, "direction to"),
        ({"direction": (1, 0, 0), "view_up": (0, 0, 0)}, "view_up to"),
        ({"direction": (math.inf, 0, 0)}, "finite"),
        ({"direction": (0, math.nan, 1)}, "finite"),
        ({"direction": (0, 0, -3)}, "across it"),
    ],
)
def test_a_camera_side_refuses_a_side_it_cannot_take(
    arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        CameraSide(**arguments)


def test_a_camera_side_keeps_its_direction_of_length_1_and_its_way_up() -> None:
    side = CameraSide(direction=(3, 0, 4), view_up=(0, 2, 1))
    assert side.direction == pytest.approx((0.6, 0, 0.8))
    # the way up need not be across the direction: the fit takes its part across it
    assert side.view_up == (0, 2, 1)
    camera = MeshCamera(position=(1, 7, 2), focal_point=(1, 1, 2), view_up=(1, 0, 1))
    assert camera.side() == CameraSide(direction=(0, 1, 0), view_up=(1, 0, 1))


def test_a_camera_near_the_largest_float_keeps_its_side() -> None:
    # the length of the direction, and the distance between the points, exceed the largest float
    side = CameraSide(direction=(1e308, 1e308, 0), view_up=(0, 0, 1e308))
    assert side.direction == pytest.approx((0.5**0.5, 0.5**0.5, 0))
    camera = MeshCamera(
        position=(1e308, 0, 0), focal_point=(-1e308, 0, 0), view_up=(1e308, 1e308, 0)
    )
    assert camera.side() == CameraSide(direction=(1, 0, 0), view_up=(1e308, 1e308, 0))
    with pytest.raises(ValueError, match="along the line it looks on"):
        MeshCamera(position=(1e308, 0, 0), focal_point=(-1e308, 0, 0), view_up=(1e308, 0, 0))


def _share(camera: MeshCamera, points: Any, aspect: float = 1.0) -> float:
    """Get the share of a view's width or height that `points` take, the larger of the two.

    In a view `aspect` times as wide as high, whose camera sees VTK's 30 degrees top to bottom,
    from the center to each edge: above 1, a point is out of the view.
    """
    position = np.array(camera.position)
    sight = np.array(camera.focal_point) - position
    sight /= np.linalg.norm(sight)
    right = np.cross(sight, camera.view_up)
    right /= np.linalg.norm(right)
    up = np.cross(right, sight)
    rays = np.asarray(points, dtype=float) - position
    depth = rays @ sight
    assert (depth > 0).all()
    slope = math.tan(math.radians(15))
    across = np.abs(rays @ right) / depth / (slope * aspect)
    along = np.abs(rays @ up) / depth / slope
    return float(max(across.max(), along.max()))


def test_the_fitted_camera_fills_a_square_view_with_the_whole_mesh_from_its_side() -> None:
    block = Mesh([[x, y, z] for x in (0, 4) for y in (1, 2) for z in (-1, 0)], {})
    camera = MeshView.fitted_camera(block)
    assert camera.focal_point == (2, 1.5, -0.5)
    assert _share(camera, block.points) == pytest.approx(0.9)
    position = np.array(camera.position) - np.array(camera.focal_point)
    assert (position[0] > 0, position[1] < 0, position[2] > 0) == (True, True, True)
    flat = Mesh([[0, 0], [3, 0], [0, 1]], {})
    flat_camera = MeshView.fitted_camera(flat)
    assert _share(flat_camera, flat.points) == pytest.approx(0.9)
    assert flat_camera.position[:2] == flat_camera.focal_point[:2]
    assert flat_camera.position[2] > 0
    assert flat_camera.view_up == (0, 1, 0)
    assert MeshView.fitted_camera(None).focal_point == (0, 0, 0)
    # no size on the screen: a camera in front of it all the same
    point = Mesh([[1, 1, 1]], {})
    assert MeshView.fitted_camera(point).focal_point == (1, 1, 1)
    line = Mesh([[0, 0, 0], [0, 0, 2]], {})
    assert _share(MeshView.preset_camera(line, CameraPreset.TOP), line.points) == 0


@pytest.mark.parametrize(
    ("preset", "side", "view_up"),
    [
        (CameraPreset.FRONT, (0, -1, 0), (0, 0, 1)),
        (CameraPreset.BACK, (0, 1, 0), (0, 0, 1)),
        (CameraPreset.LEFT, (-1, 0, 0), (0, 0, 1)),
        (CameraPreset.RIGHT, (1, 0, 0), (0, 0, 1)),
        (CameraPreset.TOP, (0, 0, 1), (0, 1, 0)),
        (CameraPreset.BOTTOM, (0, 0, -1), (0, 1, 0)),
        (CameraPreset.ISO, (1, -1, 1), (0, 0, 1)),
    ],
)
def test_a_preset_camera_fills_a_square_view_with_the_whole_mesh_from_its_side(
    preset: CameraPreset, side: tuple[int, int, int], view_up: tuple[int, int, int]
) -> None:
    # long along x: a camera too close to see it from the front sees it from the side
    block = Mesh([[x, y, z] for x in (0, 10) for y in (1, 2) for z in (-1, 0)], {})
    camera = MeshView.preset_camera(block, preset)
    assert camera.focal_point == (5, 1.5, -0.5)
    assert _share(camera, block.points) == pytest.approx(0.9)
    sight = np.array(camera.position) - np.array(camera.focal_point)
    assert np.allclose(sight / np.linalg.norm(sight), np.array(side) / np.linalg.norm(side))
    assert camera.view_up == view_up


@pytest.mark.parametrize("aspect", [0.5, 1.0, 2.0, 4.0])
def test_a_fit_fills_a_view_of_any_width_and_comes_nearer_in_a_wide_one(aspect: float) -> None:
    beam = Mesh([[x, y, z] for x in (0, 10) for y in (0, 1) for z in (0, 1)], {})
    fit = mesh_fit(beam, [], OtherCells.TRANSPARENT, CameraPreset.FRONT)
    camera = fit.camera(aspect)
    assert _share(camera, beam.points, aspect) == pytest.approx(0.9)
    # the beam along the width: a wider view takes it nearer, up to its height's limit
    square = np.linalg.norm(np.subtract(fit.camera(1.0).position, fit.focal_point))
    distance = np.linalg.norm(np.subtract(camera.position, fit.focal_point))
    assert bool(distance < square) is (aspect > 1)


def test_a_fit_fills_the_view_with_the_groups_shown_alone_and_else_with_the_mesh() -> None:
    hexahedra = [[4 * i + corner for corner in (0, 4, 6, 2, 1, 5, 7, 3)] for i in range(3)]
    points = [[x, y, z] for x in range(4) for y in (0, 1) for z in (0, 1)]
    # a line cell before the hexahedra: a group's cells numbered past the other kinds'
    mesh = Mesh(
        points,
        {CellType.LINE: [[0, 1]], CellType.HEXAHEDRON: hexahedra},
        {"end": [3], "start": [0, 1], "none": []},
    )
    end = mesh_fit(mesh, ["end"], OtherCells.HIDDEN, CameraPreset.FRONT)
    assert end.focal_point == (2.5, 0.5, 0.5)
    end_points = [[x, y, z] for x in (2, 3) for y in (0, 1) for z in (0, 1)]
    assert _share(end.camera(1.0), end_points) == pytest.approx(0.9)
    start = mesh_fit(mesh, ["start"], OtherCells.HIDDEN, CameraPreset.FRONT)
    assert start.focal_point == (0.5, 0.5, 0.5)
    # the other cells drawn, or no cell shown: the whole mesh
    for groups, other_cells in [(["end"], OtherCells.TRANSPARENT), (["none"], OtherCells.HIDDEN)]:
        assert mesh_fit(mesh, groups, other_cells, None).focal_point == (1.5, 0.5, 0.5)


def test_a_fit_fills_the_view_with_the_cells_where_a_deformation_moves_them() -> None:
    hexahedra = [[4 * i + corner for corner in (0, 4, 6, 2, 1, 5, 7, 3)] for i in range(3)]
    points = np.array([[x, y, z] for x in range(4) for y in (0, 1) for z in (0, 1)], dtype=float)
    mesh = Mesh(points, {CellType.HEXAHEDRON: hexahedra}, {"end": [2]})
    # down by x: at a scale of 5, the free end goes from 0 to -15
    displacement = np.column_stack([np.zeros((len(points), 2)), -points[:, 0]])
    moved = points + 5 * displacement
    whole = mesh_fit(mesh, [], OtherCells.HIDDEN, CameraPreset.FRONT, MeshMove(displacement, 5))
    assert whole.focal_point == (1.5, 0.5, -7)
    assert _share(whole.camera(1.0), moved) == pytest.approx(0.9)
    # the last cube alone, its points from x = 2 to 3
    end = mesh_fit(mesh, ["end"], OtherCells.HIDDEN, CameraPreset.FRONT, MeshMove(displacement, 5))
    assert end.focal_point == (2.5, 0.5, -12)
    assert _share(end.camera(1.0), moved[points[:, 0] >= 2]) == pytest.approx(0.9)


def test_a_fit_holds_the_cells_before_and_after_a_deformation_moves_them() -> None:
    # two triangles far from each other: the second one alone in the group "end"
    points = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [6, 0, 0], [8, 0, 0], [6, 1, 0]], dtype=float
    )
    mesh = Mesh(points, {CellType.TRIANGLE: [[0, 1, 2], [3, 4, 5]]}, {"end": [1]})
    # the second triangle alone moves, by -3, 2 and -1: along each axis, the box goes from an
    # end of the points before to an end of the points moved
    displacement = np.zeros((6, 3))
    displacement[3:] = [-3, 2, -1]
    move = MeshMove(displacement, 1, fits_undeformed=True)
    whole = mesh_fit(mesh, [], OtherCells.HIDDEN, CameraPreset.ISO, move)
    assert whole.focal_point == (4, 1.5, -0.5)
    end = mesh_fit(mesh, ["end"], OtherCells.HIDDEN, CameraPreset.ISO, move)
    assert end.focal_point == (5.5, 1.5, -0.5)
    # the other way: the other end of each
    back = MeshMove(displacement, -1, fits_undeformed=True)
    fit = mesh_fit(mesh, ["end"], OtherCells.HIDDEN, CameraPreset.ISO, back)
    assert fit.focal_point == (8.5, -0.5, 0.5)


def test_a_deformation_out_of_a_flat_mesh_s_plane_keeps_its_side() -> None:
    plate = Mesh([[0, 0, 0], [2, 0, 0], [2, 2, 0]], {CellType.TRIANGLE: [[0, 1, 2]]})
    displacement = np.array([[0, 0, 0], [0, 0, 0], [0, 0, 1.0]])
    fit = mesh_fit(plate, [], OtherCells.TRANSPARENT, None, MeshMove(displacement, 4))
    assert fit.direction == (0, 0, 1)
    assert fit.focal_point == (1, 1, 2)


@pytest.mark.parametrize(
    ("value", "scale"),
    [(1e300, 1e300), (1e300, 1.0)],
    ids=["infinite", "past the 32-bit numbers drawn"],
)
def test_a_deformation_too_large_to_draw_keeps_the_fit_of_the_mesh(
    value: float, scale: float
) -> None:
    mesh = Mesh([[0, 0, 0], [2, 2, 2]], {CellType.LINE: [[0, 1]]})
    displacement = np.array([[-value, 0, 0], [value, 0, 0]])
    fit = mesh_fit(mesh, [], OtherCells.TRANSPARENT, None, MeshMove(displacement, scale))
    assert fit == mesh_fit(mesh, [], OtherCells.TRANSPARENT, None)


def test_a_mesh_without_points_has_the_same_fit_with_a_deformation() -> None:
    mesh = Mesh(np.zeros((0, 3)), {})
    fit = mesh_fit(mesh, [], OtherCells.TRANSPARENT, None, MeshMove(np.zeros((0, 3)), 2))
    assert fit == mesh_fit(mesh, [], OtherCells.TRANSPARENT, None)


def test_a_fit_from_the_side_of_the_user_s_camera_keeps_its_direction_and_way_up() -> None:
    hexahedra = [[4 * i + corner for corner in (0, 4, 6, 2, 1, 5, 7, 3)] for i in range(3)]
    points = [[x, y, z] for x in range(4) for y in (0, 1) for z in (0, 1)]
    mesh = Mesh(points, {CellType.HEXAHEDRON: hexahedra}, {"end": [2]})
    # turned and rolled, far from the group and looking past it
    user = MeshCamera(position=(-20, 30, 10), focal_point=(0, 0, 0), view_up=(1, 0, 2))
    fit = mesh_fit(mesh, ["end"], OtherCells.HIDDEN, user.side())
    assert fit.focal_point == (2.5, 0.5, 0.5)
    sight = np.subtract(user.position, user.focal_point)
    assert np.allclose(fit.direction, sight / np.linalg.norm(sight))
    camera = fit.camera(1.0)
    assert camera.view_up == user.view_up
    end_points = [[x, y, z] for x in (2, 3) for y in (0, 1) for z in (0, 1)]
    assert _share(camera, end_points) == pytest.approx(0.9)


@pytest.mark.parametrize(
    "camera",
    [None, CameraPreset.FRONT, CameraSide(direction=(1, 2, 3))],
)
def test_fit_camera_keeps_a_camera_that_fits_already(
    camera: CameraPreset | CameraSide | None,
) -> None:
    view = MeshView(camera=camera)
    view.fit_camera()
    assert view.camera == camera


def test_fit_camera_turns_the_user_s_camera_into_its_side_without_reporting_a_move() -> None:
    main_view = MeshMainView()
    view = main_view.mesh
    moves: list[None] = []
    view.camera_changed.connect(lambda: moves.append(None))
    user = MeshCamera(position=(0, -5, 5), focal_point=(0, 0, 1), view_up=(0, 1, 1))
    view.camera = user
    view.fit_camera()
    assert view.camera == user.side()
    assert moves == []


@pytest.mark.parametrize(
    "camera",
    [
        None,
        CameraPreset.TOP,
        CameraSide(direction=(1, -2, 2), view_up=(0, 1, 0)),
        MeshCamera(position=(5, 4, 3), focal_point=(0, 0, 0), view_up=(0, 1, 0)),
    ],
)
def test_a_mesh_view_state_keeps_its_camera_groups_field_and_deformation_but_not_its_mesh(
    tmp_path: Path, camera: MeshCamera | CameraPreset | CameraSide | None
) -> None:
    original = MeshMainView()
    original.mesh.mesh = Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]})
    original.mesh.camera = camera
    original.mesh.shown_groups = ["volume"]
    original.mesh.other_cells = OtherCells.HIDDEN
    original.mesh.edges = False
    original.mesh.orientation_axes = True
    original.mesh.height = 600
    original.mesh.shown_field = "Displacement"
    original.mesh.shown_component = 1
    original.mesh.field_range = (0, 1)
    original.mesh.deformation = "Displacement"
    original.mesh.deformation_scale = 50
    original.mesh.undeformed = UndeformedSurface()
    path = tmp_path / "mesh.json"
    original.save_state(path)
    saved = json.loads(path.read_text())["views"]["mesh"]
    assert "mesh" not in saved
    assert "field_range" not in saved
    assert "color_scale" not in saved
    assert "undeformed" not in saved
    restored = MeshMainView()
    restored.load_state(path)
    assert restored.mesh.camera == camera
    assert restored.mesh.shown_groups == ["volume"]
    assert restored.mesh.other_cells is OtherCells.HIDDEN
    assert (restored.mesh.shown_field, restored.mesh.shown_component) == ("Displacement", 1)
    assert (restored.mesh.deformation, restored.mesh.deformation_scale) == ("Displacement", 50)
    assert restored.mesh.field_range is None
    assert restored.mesh.mesh is None
    assert restored.mesh.edges
    assert not restored.mesh.orientation_axes
    assert restored.mesh.height == 400


#: the corners of a unit cube, in VTK's order of a hexahedron's points
_CUBE = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]


def _grid(size: tuple[int, int, int], first: tuple[int, int, int] = (0, 0, 0)) -> tuple[Any, Any]:
    """Get the points of a block of unit cubes and its hexahedra, from the corner `first`."""
    nx, ny, nz = (count + 1 for count in size)
    x, y, z = np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij")
    points = np.column_stack([x.ravel(), y.ravel(), z.ravel()]) + np.array(first)
    i, j, k = (axis.ravel() for axis in np.meshgrid(*map(np.arange, size), indexing="ij"))
    hexahedra = np.column_stack([((i + dx) * ny + j + dy) * nz + k + dz for dx, dy, dz in _CUBE])
    return points.astype(float), hexahedra


#: a cube cut into 6 tetrahedra around its diagonal 0-6, and into 2 wedges along its face 0-2-6-4,
#: in VTK's order: the first face of a tetrahedron, and of a wedge, points to its other points
_TETRAHEDRA = [(0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6), (0, 5, 1, 6)]
_WEDGES = [(0, 1, 2, 4, 5, 6), (0, 2, 3, 4, 6, 7)]
#: a cube's faces, each the base of a pyramid to its center, its normal pointing in (VTK's order)
_PYRAMID_BASES = [
    (0, 1, 2, 3),
    (4, 7, 6, 5),
    (0, 4, 5, 1),
    (1, 5, 6, 2),
    (2, 6, 7, 3),
    (3, 7, 4, 0),
]


def _surface(mesh: Mesh, numbers: ArrayLike) -> MeshSurface:
    """Get the surface of the cells `numbers` of `mesh`, drawn alone."""
    (surface,) = mesh_surfaces(mesh, [numbers])
    return surface


_SOLIDS = (CellType.TETRA, CellType.PYRAMID, CellType.WEDGE, CellType.HEXAHEDRON)


def _split(hexahedra: Any, corners: Sequence[tuple[int, ...]]) -> Any:
    return np.concatenate([hexahedra[:, list(cell)] for cell in corners])


def _pyramids(points: Any, hexahedra: Any) -> tuple[Any, Any]:
    """Get the points with each cube's center, and each cube as 6 pyramids to its center."""
    centers = points[hexahedra].mean(axis=1)
    apex = len(points) + np.arange(len(hexahedra))
    bases = [hexahedra[:, list(base)] for base in _PYRAMID_BASES]
    pyramids = np.concatenate([np.column_stack([base, apex]) for base in bases])
    return np.concatenate([points, centers]), pyramids


def _normals_point_out(mesh: Mesh) -> bool:
    """Tell whether each triangle of the whole mesh's surface faces away from its cell's center."""
    surface = _surface(mesh, np.arange(mesh.cell_count))
    corners = mesh.points[surface.triangles]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    cells = [cell for indices in mesh.cells.values() for cell in indices.tolist()]
    centers = np.array(
        [mesh.points[cells[number]].mean(axis=0) for number in surface.triangle_cells]
    )
    return bool((np.einsum("ij,ij->i", normals, corners.mean(axis=1) - centers) > 0).all())


@pytest.mark.parametrize(
    ("kind", "cells", "triangles", "edges", "segments"),
    [
        (CellType.LINE, [[0, 1]], 0, 0, 1),
        (CellType.TRIANGLE, [[0, 1, 2]], 1, 3, 0),
        (CellType.QUAD, [[0, 1, 2, 3]], 2, 4, 0),
        (CellType.TETRA, _TETRAHEDRA[:1], 4, 6, 0),
        (CellType.PYRAMID, [(0, 1, 2, 3, 6)], 6, 8, 0),
        (CellType.WEDGE, _WEDGES[:1], 8, 9, 0),
        (CellType.HEXAHEDRON, [tuple(range(8))], 12, 12, 0),
    ],
)
def test_a_cell_s_surface_is_its_faces_as_triangles_and_their_edges_without_diagonals(
    kind: CellType, cells: list[tuple[int, ...]], triangles: int, edges: int, segments: int
) -> None:
    mesh = Mesh(_CUBE, {kind: cells})
    surface = _surface(mesh, [0])
    assert len(surface.triangles) == triangles
    assert surface.triangle_cells.tolist() == [0] * triangles
    assert len(surface.edges) == edges
    assert surface.segments.tolist() == ([list(cells[0])] if segments else [])
    if kind in _SOLIDS:
        assert _normals_point_out(mesh)


def test_two_cells_hide_the_face_they_share_unless_one_is_alone() -> None:
    points, hexahedra = _grid((2, 1, 1))
    mesh = Mesh(points, {CellType.HEXAHEDRON: hexahedra})
    both = _surface(mesh, [0, 1])
    assert len(both.triangles) == 2 * 10
    assert sorted(both.triangle_cells.tolist()) == [0] * 10 + [1] * 10
    assert len(both.edges) == 20  # 12 points and 10 faces, a closed surface: 12 + 10 - 2
    # a group of one: its face against the other cell shows
    first = _surface(mesh, [0])
    assert len(first.triangles) == 2 * 6
    assert mesh.points[first.triangles].max() == 1
    # faces that share 3 of their 4 points are two faces: a cube on another, its corner moved
    above = [(0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1.2, 2), (0, 1.2, 1)]
    hexahedra = [range(8), [4, 5, 6, 12, 8, 9, 10, 11]]
    twisted = Mesh([*_CUBE, *above], {CellType.HEXAHEDRON: hexahedra})
    assert len(_surface(twisted, [0, 1]).triangles) == 2 * 12


def test_flat_cells_and_lines_pass_through_and_cells_are_numbered_across_kinds() -> None:
    points, hexahedra = _grid((1, 1, 1))
    mesh = Mesh(
        points,
        {
            CellType.LINE: [[0, 7]],
            CellType.QUAD: [hexahedra[0, :4]],
            CellType.HEXAHEDRON: hexahedra,
        },
    )
    surface = _surface(mesh, [2, 1, 0])
    assert surface.segments.tolist() == [[0, 7]]
    assert surface.segment_cells.tolist() == [0]
    # the quad takes the place of the cube's face that it lies on, whose value colors it first
    assert sorted(surface.triangle_cells.tolist()) == [1] * 2 + [2] * 10
    assert surface.triangle_value_cells.tolist() == [2] * 12
    assert _surface(mesh, [2]).segments.tolist() == []


def _skinned_block(first_point: int = 0) -> tuple[Mesh, int]:
    """Get a block of 2 x 2 x 2 cubes, then the quads of its skin, and the count of cubes.

    Each quad's points start at its point `first_point`, the other way around than its cube's.
    """
    points, hexahedra = _grid((2, 2, 2))
    outer = _surface(Mesh(points, {CellType.HEXAHEDRON: hexahedra}), range(8)).triangles
    half = len(outer) // 2
    # a quad's two triangles: its corners 0, 1, 2, then 0, 2, 3
    quads = np.column_stack([outer[:half], outer[half:, 2]])[:, ::-1]
    quads = np.roll(quads, first_point, axis=1)
    return Mesh(points, {CellType.HEXAHEDRON: hexahedra, CellType.QUAD: quads}), len(hexahedra)


@pytest.mark.parametrize("first_point", [0, 1])
def test_a_block_and_its_skin_have_one_face_at_each_place(first_point: int) -> None:
    mesh, cubes = _skinned_block(first_point)
    surface = _surface(mesh, range(mesh.cell_count))
    assert len(surface.triangles) == 2 * 24
    centers = {tuple(mesh.points[[a, c]].mean(axis=0)) for a, _b, c in surface.triangles[:24]}
    assert len(centers) == 24
    # the skin's quads, each colored first by the cube that it lies on
    assert (surface.triangle_cells >= cubes).all()
    assert sorted(set(surface.triangle_value_cells.tolist())) == list(range(cubes))
    for triangle, cube in zip(surface.triangles, surface.triangle_value_cells):
        assert set(triangle.tolist()) <= set(mesh.cells[CellType.HEXAHEDRON][cube].tolist())


def test_of_two_2d_cells_at_a_place_the_last_one_is_drawn_with_its_own_value() -> None:
    surface = _surface(Mesh(_CUBE, {CellType.QUAD: [[0, 1, 2, 3], [3, 2, 1, 0]]}), [0, 1])
    assert surface.triangle_cells.tolist() == [1, 1]
    assert surface.triangle_value_cells.tolist() == [1, 1]


def test_a_triangle_takes_the_place_of_a_tetrahedron_s_face() -> None:
    cells = {CellType.TETRA: [[0, 1, 2, 3]], CellType.TRIANGLE: [[2, 0, 1]]}
    surface = _surface(Mesh(_POINTS, cells), [0, 1])
    assert sorted(surface.triangle_cells.tolist()) == [0, 0, 0, 1]
    assert surface.triangle_value_cells.tolist() == [0] * 4


def test_a_2d_cell_takes_the_place_of_the_faces_of_the_other_parts_and_the_last_one_wins() -> None:
    mesh, cubes = _skinned_block()
    skin = np.arange(cubes, mesh.cell_count)
    # the skin before the block or after it: the same faces
    for parts in ([skin, range(cubes)], [range(cubes), skin]):
        surfaces = mesh_surfaces(mesh, parts)
        assert sorted(len(surface.triangles) for surface in surfaces) == [0, 48]
    # a half of the skin in two groups: the last one draws it
    first, second = mesh_surfaces(mesh, [skin, skin[:12]])
    assert sorted(set(first.triangle_cells.tolist())) == skin[12:].tolist()
    assert sorted(set(second.triangle_cells.tolist())) == skin[:12].tolist()
    # two solids that touch keep the face of each: inside the part, they face away
    left, right = mesh_surfaces(mesh, [range(4), range(4, 8)])
    assert (len(left.triangles), len(right.triangles)) == (2 * 16, 2 * 16)


def _vtk_grid(mesh: Mesh) -> Any:
    """Get VTK's grid of the cells of `mesh`."""
    from vtkmodules.util.numpy_support import numpy_to_vtk  # noqa: PLC0415 (VTK: skipped without)
    from vtkmodules.vtkCommonCore import vtkIdList, vtkPoints  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkCommonDataModel import vtkUnstructuredGrid  # noqa: PLC0415 (VTK's)

    vtk_types = {
        CellType.LINE: 3,
        CellType.TRIANGLE: 5,
        CellType.QUAD: 9,
        CellType.TETRA: 10,
        CellType.HEXAHEDRON: 12,
        CellType.WEDGE: 13,
        CellType.PYRAMID: 14,
    }
    grid = vtkUnstructuredGrid()
    vtk_points = vtkPoints()
    vtk_points.SetData(numpy_to_vtk(mesh.points, deep=True))
    grid.SetPoints(vtk_points)
    for kind, indices in mesh.cells.items():
        for cell in indices.tolist():
            ids = vtkIdList()
            for index in cell:
                ids.InsertNextId(index)
            grid.InsertNextCell(vtk_types[kind], ids)
    return grid


def _vtk_valid(grid: Any) -> bool:
    """Tell whether VTK finds each cell of `grid` valid: its points in its order, its faces out."""
    from vtkmodules.vtkFiltersGeneral import vtkCellValidator  # noqa: PLC0415 (VTK's)

    validator = vtkCellValidator()
    validator.SetInputData(grid)
    validator.Update()
    states = validator.GetOutput().GetCellData().GetArray("ValidityState")
    return all(states.GetTuple1(number) == 0 for number in range(states.GetNumberOfTuples()))


def _vtk_counts(grid: Any) -> tuple[int, int, int]:
    """Get the triangles, the faces' edges and the lines that VTK's surface filter draws."""
    from vtkmodules.vtkCommonDataModel import vtkPolyData  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkFiltersCore import vtkExtractEdges  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter  # noqa: PLC0415 (VTK's)

    surface = vtkDataSetSurfaceFilter()
    surface.SetInputData(grid)
    surface.Update()
    polygons = surface.GetOutput()
    cells = [polygons.GetCell(number) for number in range(polygons.GetNumberOfCells())]
    triangles = sum(cell.GetNumberOfPoints() - 2 for cell in cells if cell.GetCellDimension() == 2)
    lines = sum(cell.GetCellDimension() == 1 for cell in cells)
    # of the faces only: VTK 9.7 also takes the lines' edges, which 9.6 left out
    faces = vtkPolyData()
    faces.SetPoints(polygons.GetPoints())
    faces.SetPolys(polygons.GetPolys())
    edges = vtkExtractEdges()
    edges.SetInputData(faces)
    edges.Update()
    return triangles, edges.GetOutput().GetNumberOfCells(), lines


def test_the_surface_draws_what_vtk_s_surface_filter_draws() -> None:
    pytest.importorskip("vtkmodules.vtkFiltersGeometry")
    points, hexahedra = _grid((3, 2, 2))
    blocks = [(points, {CellType.HEXAHEDRON: hexahedra})]
    for kind, corners in ((CellType.TETRA, _TETRAHEDRA), (CellType.WEDGE, _WEDGES)):
        moved, cubes = _grid((3, 2, 2), first=(0, 0, 3 * (len(blocks))))
        blocks.append((moved, {kind: _split(cubes, corners)}))
    centered, pyramids = _pyramids(*_grid((3, 2, 2), first=(0, 0, 9)))
    blocks.append((centered, {CellType.PYRAMID: pyramids}))
    # flat cells and a line, apart from the blocks: two quads, a triangle on one's side
    flat = [(0, 0, 13), (1, 0, 13), (2, 0, 13), (0, 1, 13), (1, 1, 13), (2, 1, 13), (3, 1, 13)]
    blocks.append(
        (
            np.array(flat, dtype=float),
            {
                CellType.QUAD: [[0, 1, 4, 3], [1, 2, 5, 4]],
                CellType.TRIANGLE: [[2, 6, 5]],
                CellType.LINE: [[0, 6]],
            },
        )
    )
    all_points: list[Any] = []
    all_cells: dict[CellType, list[Any]] = {}
    for block_points, cells in blocks:
        start = sum(len(p) for p in all_points)
        all_points.append(block_points)
        for kind, indices in cells.items():
            all_cells.setdefault(kind, []).append(np.asarray(indices) + start)
    mesh = Mesh(
        np.concatenate(all_points),
        {kind: np.concatenate(parts) for kind, parts in all_cells.items()},
    )
    surface = _surface(mesh, np.arange(mesh.cell_count))
    counts = (len(surface.triangles), len(surface.edges), len(surface.segments))
    grid = _vtk_grid(mesh)
    assert counts == _vtk_counts(grid)
    from vtkmodules.vtkCommonCore import vtkVersion  # noqa: PLC0415 (VTK's)

    # VTK 9.7 turned its wedges over: 9.6 finds a wedge of 9.7's order inside out
    if (vtkVersion.GetVTKMajorVersion(), vtkVersion.GetVTKMinorVersion()) >= (9, 7):
        assert _vtk_valid(grid)
    solids = {kind: mesh.cells[kind] for kind in _SOLIDS}
    assert _normals_point_out(Mesh(mesh.points, solids))


@given(
    first=st.tuples(st.integers(0, 2), st.integers(0, 2), st.integers(0, 2)),
    size=st.tuples(st.integers(1, 2), st.integers(1, 2), st.integers(1, 2)),
    tetrahedra=st.booleans(),
    order=st.randoms(use_true_random=False),
)
def test_a_block_s_surface_is_closed_and_has_the_block_s_faces(
    first: tuple[int, int, int], size: tuple[int, int, int], tetrahedra: bool, order: Any
) -> None:
    """Any block of a grid of cubes, or of tetrahedra, numbered after a line, in any order.

    So are the points: the faces then hold their points' numbers in any order too.
    """
    points, hexahedra = _grid((4, 4, 4))
    places = list(range(len(points)))
    order.shuffle(places)
    points, hexahedra = points[places], np.argsort(places)[hexahedra]
    cube = np.arange(64).reshape(4, 4, 4)
    numbers = cube[tuple(slice(f, f + s) for f, s in zip(first, size))].reshape(-1)
    cells = _split(hexahedra, _TETRAHEDRA) if tetrahedra else hexahedra
    if tetrahedra:
        numbers = np.concatenate([numbers + 64 * part for part in range(len(_TETRAHEDRA))])
    kind = CellType.TETRA if tetrahedra else CellType.HEXAHEDRON
    mesh = Mesh(points, {CellType.LINE: [[0, 1]], kind: cells})
    shuffled = numbers.tolist()
    order.shuffle(shuffled)
    surface = _surface(mesh, np.array(shuffled) + 1)

    a, b, c = size
    squares = 2 * (a * b + b * c + c * a)
    assert len(surface.triangles) == 2 * squares
    # closed: each side of a triangle is a side of one other triangle
    sides = np.sort(surface.triangles[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    _, counts = np.unique(sides, axis=0, return_counts=True)
    assert set(counts.tolist()) == {2}
    if not tetrahedra:
        # the squares' sides: Euler's formula on the block's surface, of genus 0
        corners = (a + 1) * (b + 1) * (c + 1) - (a - 1) * (b - 1) * (c - 1)
        assert len(surface.edges) == corners + squares - 2
    assert surface.segments.tolist() == []


def test_a_mesh_s_digest_names_its_content_and_survives_a_pickle() -> None:
    restored = pickle.loads(pickle.dumps(_TETRA))  # noqa: S301 (the test's own bytes)
    assert restored.digest == _TETRA.digest
    assert Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]}).digest == _TETRA.digest
    others = [
        Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}),
        Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"cell": [0]}),
        Mesh(_POINTS, {CellType.QUAD: [[0, 1, 2, 3]]}, {"volume": [0]}),
        Mesh(np.array(_POINTS) * 2, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]}),
    ]
    assert len({_TETRA.digest, *(mesh.digest for mesh in others)}) == 5
    # a group can have the name of a kind of cells, and its numbers be those of a cell's points
    lines = {CellType.LINE: [[0, 1], [1, 2], [2, 3], [3, 0]]}
    grouped = Mesh(_POINTS, lines, {"tetra": [0, 1, 2, 3]})
    assert grouped.digest != Mesh(_POINTS, {**lines, CellType.TETRA: [[0, 1, 2, 3]]}).digest


def _with_field(name: str, values: Any, on: FieldLocation = FieldLocation.POINTS) -> Mesh:
    return Mesh(
        _POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, {"volume": [0]}, {name: MeshField(values, on=on)}
    )


def test_a_field_s_digest_names_its_values_and_the_mesh_s_digest_leaves_them_out() -> None:
    field = MeshField([0.0, 1.0, 2.0, 3.0], on=FieldLocation.POINTS)
    others = [
        MeshField([0.0, 1.0, 2.0, 4.0], on=FieldLocation.POINTS),
        MeshField([0.0, 1.0, 2.0, 3.0], on=FieldLocation.CELLS),
        # the same bytes in two components
        MeshField([[0.0, 1.0], [2.0, 3.0]], on=FieldLocation.POINTS),
        MeshField([[0.0, 1.0], [2.0, 3.0]], on=FieldLocation.POINTS, component_names="ab"),
    ]
    assert len({field.digest, *(other.digest for other in others)}) == 5
    # as many bytes, all 0, for 4 numbers and for 2
    single = MeshField(np.zeros(4, "float32"), FieldLocation.POINTS)
    assert MeshField(np.zeros(2), FieldLocation.POINTS).digest != single.digest
    assert MeshField([0, 1, 2, 3], on=FieldLocation.POINTS).digest == field.digest
    restored = pickle.loads(pickle.dumps(field))  # noqa: S301 (the test's own bytes)
    assert restored.digest == field.digest
    meshes = [_with_field("t", [0.0, 1.0, 2.0, 3.0]), _with_field("s", [1.0], FieldLocation.CELLS)]
    assert {mesh.digest for mesh in meshes} == {_TETRA.digest}


def test_arrays_in_fortran_order_give_the_digests_of_the_same_values_in_c_order() -> None:
    # a transposed array, such as a displacement stacked by component, has no C buffer to hash
    by_component = np.array([[0.0, 1.0, 2.0, 3.0], [4.0, 5.0, 6.0, 7.0]])
    in_c_order = Mesh(
        _POINTS,
        {CellType.TETRA: [[0, 1, 2, 3]]},
        fields={"u": MeshField(by_component.T.copy(), on=FieldLocation.POINTS)},
    )
    in_fortran_order = Mesh(
        np.asfortranarray(np.array(_POINTS, dtype=np.float64)),
        {CellType.TETRA: [[0, 1, 2, 3]]},
        fields={"u": MeshField(by_component.T, on=FieldLocation.POINTS)},
    )
    assert (in_fortran_order.digest, in_fortran_order.fields["u"].digest) == (
        in_c_order.digest,
        in_c_order.fields["u"].digest,
    )


#: a displacement on the tetrahedron's points: its magnitudes are 0, 5, NaN and 13
_DISPLACEMENT = MeshField(
    [[0.0, 0.0], [3.0, 4.0], [np.nan, 1.0], [5.0, -12.0]],
    on=FieldLocation.POINTS,
    component_names=["DX", "DY"],
)
_DISPLACED = Mesh(_POINTS, {CellType.TETRA: [[0, 1, 2, 3]]}, fields={"Displacement": _DISPLACEMENT})


@pytest.mark.parametrize(
    ("component", "field_range", "title", "ends", "positions"),
    [
        (None, None, "Displacement (Magnitude)", (0, 13), [0, 5 / 13, None, 1]),
        (1, None, "Displacement (DY)", (-12, 4), [0.75, 1, 13 / 16, 0]),
        (0, None, "Displacement (DX)", (0, 5), [0, 0.6, None, 1]),
        # past the range's ends: at the ends
        (0, (1.0, 4.0), "Displacement (DX)", (1, 4), [0, 2 / 3, None, 1]),
    ],
)
def test_a_field_colors_its_magnitude_or_a_component_over_its_values_or_a_range(
    component: Optional[int],
    field_range: Optional[tuple[float, float]],
    title: str,
    ends: tuple[float, float],
    positions: list[Optional[float]],
) -> None:
    coloring = field_coloring(
        _DISPLACED, "Displacement", component, field_range, ColorScale.sequential()
    )
    assert coloring is not None
    assert (coloring.on, coloring.title, (coloring.low, coloring.high)) == (
        FieldLocation.POINTS,
        title,
        ends,
    )
    expected = np.array([math.nan if value is None else value for value in positions])
    np.testing.assert_allclose(coloring.positions, expected)


def test_a_scale_s_own_ends_win_over_the_field_s_values() -> None:
    coloring = field_coloring(
        _DISPLACED, "Displacement", 0, None, ColorScale.sequential(low=-5, high=5)
    )
    assert coloring is not None
    assert (coloring.low, coloring.high) == (-5, 5)
    np.testing.assert_allclose(coloring.positions, [0.5, 0.8, math.nan, 1])


@pytest.mark.parametrize("field_range", [None, (0, 1000)])
def test_a_field_by_the_logarithm_starts_from_its_lowest_value_over_0(
    field_range: Optional[tuple[float, float]],
) -> None:
    mesh = _with_field("Strain", [0, 10, 100, 1000])
    scale = ColorScale.sequential(spacing=LogSpacing())
    coloring = field_coloring(mesh, "Strain", None, field_range, scale)
    assert coloring is not None
    assert (coloring.low, coloring.high) == (10, 1000)
    np.testing.assert_allclose(coloring.positions, [0, 0, 0.5, 1])


def test_a_field_s_value_on_the_edge_of_a_band_takes_the_band_above() -> None:
    scale = ColorScale.sequential(bands=3)
    coloring = field_coloring(_with_field("T", [0, 1, 2, 3]), "T", None, None, scale)
    assert coloring is not None
    assert len(mesh_table(scale)) == 3
    # further into the band than a GPU rounds a place, about 1/256 of an entry of the table
    inside = coloring.positions[:3].astype(np.float32) - np.array([0, 1, 2]) / 3
    assert (inside > 1 / (256 * MESH_BAND_ENTRIES)).all()
    assert inside == pytest.approx(0, abs=1e-4)  # and no further than the eye sees


@pytest.mark.parametrize(
    ("name", "component"), [("Missing", None), ("Displacement", 2), ("Displacement", -1)]
)
def test_a_field_or_component_the_mesh_lacks_leaves_every_cell_without_a_value(
    name: str, component: Optional[int]
) -> None:
    coloring = field_coloring(_DISPLACED, name, component, None, ColorScale.sequential())
    assert coloring is not None
    assert (coloring.on, coloring.title, coloring.low, coloring.high) == (
        FieldLocation.CELLS,
        "",
        None,
        None,
    )
    assert np.isnan(coloring.positions).tolist() == [True]


def test_a_field_of_one_component_is_named_alone_and_one_without_values_has_no_range() -> None:
    mesh = _with_field("Temperature", [np.nan] * 4)
    coloring = field_coloring(mesh, "Temperature", None, None, ColorScale.sequential())
    assert coloring is not None
    assert (coloring.title, coloring.low, coloring.high) == ("Temperature", None, None)
    assert np.isnan(coloring.positions).all()
    assert field_coloring(mesh, None, None, None, ColorScale.sequential()) is None
    assert field_coloring(None, "Temperature", None, None, ColorScale.sequential()) is None


def test_a_deformation_moves_the_points_by_a_field_of_2_or_3_components_on_the_points() -> None:
    # in the plane: z doesn't move; a point without a value stays
    np.testing.assert_array_equal(
        mesh_displacement(_DISPLACED, "Displacement"),
        [[0, 0, 0], [3, 4, 0], [0, 1, 0], [5, -12, 0]],
    )
    spatial = _with_field("Move", [[1, 2, 3], [4, 5, 6], [7, 8, 9], [np.nan, np.nan, 1]])
    np.testing.assert_array_equal(
        mesh_displacement(spatial, "Move"), [[1, 2, 3], [4, 5, 6], [7, 8, 9], [0, 0, 1]]
    )
    # without NaN, the field's own values: no copy for each session that shows it
    whole = _with_field("Move", [[1, 2, 3], [4, 5, 6], [7, 8, 9], [0, 0, 1]])
    assert mesh_displacement(whole, "Move") is whole.fields["Move"].values
    # float32 values stay so, with a z added
    single = _with_field("Move", np.ones((4, 2), "float32"))
    moved = mesh_displacement(single, "Move")
    assert moved is not None
    assert moved.dtype == np.float32


@pytest.mark.parametrize(
    ("mesh", "name"),
    [
        (None, "Displacement"),
        (_DISPLACED, None),
        (_DISPLACED, "Missing"),
        (_with_field("Temperature", [1.0, 2.0, 3.0, 4.0]), "Temperature"),
        (_with_field("Strain", [[1, 2, 3, 4]] * 4), "Strain"),
        (_with_field("Load", [[1, 2, 3]], on=FieldLocation.CELLS), "Load"),
        # as many corners as points: still not a value per point
        (_with_field("Stress", [[1, 2, 3]] * 4, on=FieldLocation.CORNERS), "Stress"),
    ],
)
def test_a_deformation_without_a_field_of_2_or_3_components_on_the_points_moves_none(
    mesh: Optional[Mesh], name: Optional[str]
) -> None:
    assert mesh_displacement(mesh, name) is None


@pytest.mark.parametrize("scale", [math.inf, math.nan])
def test_a_mesh_view_refuses_a_deformation_scale_that_is_not_finite(scale: float) -> None:
    with pytest.raises(ValueError, match="give a finite number"):
        MeshView(deformation_scale=scale)


def test_a_point_of_a_cell_gives_that_cell_s_corner_at_it_numbered_after_the_cells_before() -> None:
    points = [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0), (0, 0, 1)]
    mesh = Mesh(
        points,
        {
            # corners 0 to 7: two quads that share the points 1 and 4
            CellType.QUAD: [[0, 1, 4, 3], [1, 2, 5, 4]],
            # corners 8 to 10: a triangle that holds its point 6 twice
            CellType.TRIANGLE: [[6, 0, 6]],
            # corners 11 and 12
            CellType.LINE: [[3, 4]],
        },
    )
    cells = [0, 1, 0, 1, 2, 2, 3, 3]
    shown = [1, 1, 4, 4, 0, 6, 3, 4]
    assert corner_numbers(mesh, cells, shown).tolist() == [1, 4, 2, 7, 9, 8, 11, 12]
    assert corner_numbers(mesh, [], []).tolist() == []


def test_a_field_of_an_empty_mesh_has_no_positions_and_no_range() -> None:
    empty = Mesh(
        np.zeros((0, 3)),
        {},
        fields={"Displacement": MeshField(np.zeros((0, 2)), on=FieldLocation.POINTS)},
    )
    coloring = field_coloring(empty, "Displacement", None, None, ColorScale.sequential())
    assert coloring is not None
    assert (coloring.title, coloring.positions.tolist(), coloring.low, coloring.high) == (
        "Displacement (Magnitude)",
        [],
        None,
        None,
    )


@pytest.mark.parametrize("field_range", [(2.0, 1.0), (0.0, math.inf), (math.nan, 1.0)])
def test_a_mesh_view_refuses_a_range_it_cannot_color_by(field_range: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="give finite low <= high"):
        MeshView(field_range=field_range)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"edge_width": 0}, "give a positive width"),
        ({"edge_width": math.inf}, "give a positive width"),
        ({"edge_color": "red"}, "give the color as #rrggbb"),
    ],
)
def test_a_mesh_view_refuses_edges_it_cannot_draw(arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        MeshView(**arguments)


@pytest.mark.parametrize("look", [UndeformedEdges, UndeformedSurface])
@pytest.mark.parametrize("opacity", [-0.1, 1.1, math.nan])
def test_the_mesh_before_its_deformation_refuses_an_opacity_out_of_0_to_1(
    look: type[Union[UndeformedEdges, UndeformedSurface]], opacity: float
) -> None:
    with pytest.raises(ValueError, match="opacity"):
        look(opacity=opacity)


def _mixed_block() -> tuple[Any, dict[CellType, Any]]:
    """Get a row of 4 cubes: a hexahedron, 6 tetrahedra, 2 wedges and 6 pyramids (VTK's order)."""
    points, hexahedra = _grid((4, 1, 1))
    centered, pyramids = _pyramids(points, hexahedra[3:])
    return centered, {
        CellType.HEXAHEDRON: hexahedra[:1],
        CellType.TETRA: _split(hexahedra[1:2], _TETRAHEDRA),
        CellType.WEDGE: _split(hexahedra[2:3], _WEDGES),
        CellType.PYRAMID: pyramids,
    }


def _bottom() -> Any:
    """Get the quads under the row of 4 cubes of `_mixed_block`, on the plane z = 0."""
    _points, hexahedra = _grid((4, 1, 1))
    return hexahedra[:, :4]


def _same_cells(mesh: Mesh, cells: dict[CellType, Any]) -> bool:
    """Tell whether `mesh` has `cells`, the points of each in the same order, in any order."""
    return {
        kind: {tuple(cell) for cell in indices.tolist()} for kind, indices in cells.items()
    } == {kind: {tuple(cell) for cell in mesh.cells[kind].tolist()} for kind in cells}


def _rows(mesh: Mesh, numbers: Any) -> set[tuple[int, ...]]:
    """Get the points of the cells `numbers` of `mesh`, a tuple per cell."""
    cells = [tuple(cell) for indices in mesh.cells.values() for cell in indices.tolist()]
    return {cells[number] for number in np.asarray(numbers).tolist()}


def _solids(mesh: Mesh) -> Mesh:
    return Mesh(mesh.points, {kind: mesh.cells[kind] for kind in _SOLIDS if kind in mesh.cells})


class _MeshioBlock(NamedTuple):
    type: str
    data: list[list[int]]


class _MeshioMesh(NamedTuple):
    """What a meshio or meshlane mesh has: on every Python, as meshlane needs 3.10."""

    points: Any
    cells: list[_MeshioBlock]
    cell_sets: dict[str, list[Optional[list[int]]]]
    point_data: Mapping[str, Any] = MappingProxyType({})
    cell_data: Mapping[str, list[Any]] = MappingProxyType({})
    field_data: Mapping[str, Any] = MappingProxyType({})


def _meshio_with_data(**data: Any) -> _MeshioMesh:
    """Get a meshio mesh with blocks in another order than a mesh's, and `data`.

    Its cells: a vertex, a triangle, a tetrahedron and two triangles, numbered 0 to 4, then an
    empty block of quads. A mesh's cells are the triangles 1, 3 and 4, then the tetrahedron 2.
    """
    blocks = [
        _MeshioBlock("vertex", [[4]]),
        _MeshioBlock("triangle", [[0, 2, 1]]),
        _MeshioBlock("tetra", [[0, 1, 2, 3]]),
        _MeshioBlock("triangle", [[0, 1, 3], [1, 2, 3]]),
        _MeshioBlock("quad", []),
    ]
    return _MeshioMesh([*_POINTS, [1, 1, 1]], blocks, {}, **data)


def _values(mesh: Mesh, name: str) -> list[Any]:
    """Get the values of the field `name` as lists, None for NaN."""
    return [
        None if np.isnan(row).any() else row.tolist()
        for row in mesh.fields[name].values.reshape(len(mesh.fields[name].values), -1)
    ]


def test_a_meshio_mesh_s_data_become_fields_whose_cell_values_follow_the_mesh_s_cells() -> None:
    mesh = Mesh.from_meshlane(
        _meshio_with_data(
            point_data={
                "T": np.arange(5.0),
                "Q": np.arange(5.0),
                "point_tags": np.zeros(5, dtype=int),
                "vtkOriginalPointIds": np.arange(5),  # in a VTU file that ParaView wrote
                "label": np.array(list("abcde")),
            },
            cell_data={
                "T": [[9.0], [10.0], [11.0], [13.0, 14.0], []],  # hidden by the point data
                "P": [[9.0], [10.0], None, [13.0, 14.0], []],
                "V[1] - 0.5": [None, [[1, 2]], [[3, 4]], [[5, 6], [7, 8]], np.zeros((0, 2))],
                "cell_tags": [[0], [0], [0], [0, 0], []],
                "gmsh:physical": [[1], [1], [1], [1, 1], []],
                "S_ELNO": [None, np.ones((1, 3, 2)), None, None, None],
            },
            # a MED file's: the components of each field, in the order of the fields
            field_data={
                "med:field_units": {"V": (b"", b""), "P": (b"", b""), "Q": (b"", b"")},
                # a name with a space: meshlane splits it in two
                "med:nom": [["VX", "VY"], ["P"], ["Q", "1"]],
            },
        )
    )
    assert list(mesh.fields) == ["T", "Q", "P", "V[1] - 0.5"]
    assert mesh.fields["T"].on is FieldLocation.POINTS
    assert mesh.fields["T"].values.tolist() == [0, 1, 2, 3, 4]
    assert mesh.fields["P"].on is FieldLocation.CELLS
    assert _values(mesh, "P") == [[10], [13], [14], None]  # the tetrahedron has none
    assert _values(mesh, "V[1] - 0.5") == [[1, 2], [5, 6], [7, 8], [3, 4]]
    assert mesh.fields["V[1] - 0.5"].component_names == ("VX", "VY")
    assert mesh.fields["P"].component_names == ("P",)
    assert mesh.fields["T"].component_names == ("0",)  # a field the file doesn't name
    assert mesh.fields["Q"].component_names == ("0",)  # names that don't fit its components
    picked = Mesh.from_meshlane(
        _meshio_with_data(
            point_data={"T": np.arange(5.0)}, cell_data={"cell_tags": [[0], [0], [0], [0, 0], []]}
        ),
        fields=["cell_tags"],
    )
    assert list(picked.fields) == ["cell_tags"]


@pytest.mark.parametrize(
    ("fields", "error", "message"),
    [
        ("P", TypeError, r"fields='P', a name: give a list of names, \['P'\]"),
        (["Q"], ValueError, "Cannot find the field 'Q': the mesh's fields are 'T', 'P'"),
        (["S_ELNO"], ValueError, r"several values per cell of block 1 \(triangle\), such as"),
        (["short"], ValueError, r"of 1 values on the 2 cells of block 3 \(triangle\)"),
        (["mixed"], ValueError, "'mixed' of blocks of different counts of components"),
        (["label"], ValueError, "'label' of <U1 values: give numbers"),
    ],
)
def test_a_meshio_mesh_s_data_that_a_field_cannot_hold_raises(
    fields: Any, error: type[Exception], message: str
) -> None:
    data = _meshio_with_data(
        point_data={"T": np.arange(5.0)},
        cell_data={
            "P": [None] * 5,
            "S_ELNO": [None, np.ones((1, 3, 2)), None, None, None],
            "short": [None, None, None, [1.0], None],
            "mixed": [None, [1.0], [[1.0, 2.0]], None, None],
            "label": [None, ["a"], None, None, None],
        },
    )
    with pytest.raises(error, match=message):
        Mesh.from_meshlane(data, fields=fields)


def test_a_meshio_mesh_joins_its_blocks_of_a_kind_keeps_the_corners_and_skips_vertices() -> None:
    points = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]]
    tetra10 = [0, 1, 2, 3, *[4] * 6]  # its mid-side points after its corners
    blocks = [
        _MeshioBlock("vertex", [[4]]),
        _MeshioBlock("triangle", [[0, 2, 1]]),
        _MeshioBlock("tetra10", [tetra10]),
        _MeshioBlock("triangle6", [[0, 1, 3, 4, 4, 4], [1, 2, 3, 4, 4, 4]]),
        _MeshioBlock("quad", []),
    ]
    sets: dict[str, list[Optional[list[int]]]] = {
        "faces": [None, [0], [], [1], []],
        "corner": [[0], None, None, None, None],
    }
    mesh = Mesh.from_meshlane(_MeshioMesh(points, blocks, sets))
    assert list(mesh.cells) == [CellType.TRIANGLE, CellType.TETRA]
    assert mesh.cells[CellType.TRIANGLE].tolist() == [[0, 2, 1], [0, 1, 3], [1, 2, 3]]
    assert mesh.cells[CellType.TETRA].tolist() == [[0, 1, 2, 3]]
    assert mesh.groups["faces"].tolist() == [0, 2]
    assert mesh.groups["corner"].tolist() == []


@pytest.mark.parametrize("kind", ["polygon", "polyhedron6", "VTK_LAGRANGE_TRIANGLE"])
def test_a_meshio_mesh_of_cells_that_a_mesh_cannot_hold_raises(kind: str) -> None:
    blocks = [_MeshioBlock("triangle", [[0, 1, 2]]), _MeshioBlock(kind, [[0, 1, 2]])]
    with pytest.raises(ValueError, match=f"meshio's {kind} cells"):
        Mesh.from_meshlane(_MeshioMesh(_POINTS, blocks, {}))


@pytest.mark.parametrize("number", [-1, 2])
def test_a_meshio_set_of_cells_outside_their_block_raises(number: int) -> None:
    # the cell 2 of the first block would be the quad, the cell 2 of the mesh
    blocks = [
        _MeshioBlock("triangle", [[0, 1, 2], [0, 1, 3]]),
        _MeshioBlock("quad", [[0, 1, 2, 3]]),
    ]
    sets: dict[str, list[Optional[list[int]]]] = {"faces": [[number], None]}
    with pytest.raises(
        ValueError, match=r"'faces' of cells outside the 2 cells of block 0 \(triangle\)"
    ):
        Mesh.from_meshlane(_MeshioMesh(_POINTS, blocks, sets))


def test_a_med_file_read_with_meshlane_keeps_its_cells_their_order_and_its_face_group(
    tmp_path: Path,
) -> None:
    meshlane = pytest.importorskip("meshlane")
    pytest.importorskip("h5py")
    points, cells = _mixed_block()
    blocks = [("vertex", [[0]]), *((kind.value, indices) for kind, indices in cells.items())]
    blocks.append(("quad", _bottom()))
    sets = {"bottom": [np.zeros(0, dtype=int)] * (len(blocks) - 1) + [np.arange(4)]}
    path = tmp_path / "block.med"
    meshlane.write(path, meshlane.Mesh(points, blocks, cell_sets=sets))

    mesh = Mesh.from_meshlane(meshlane.read(path))
    assert mesh.cell_count == 1 + 6 + 2 + 6 + 4  # the vertex left out
    assert _same_cells(mesh, {**cells, CellType.QUAD: _bottom()})
    assert _rows(mesh, mesh.groups["bottom"]) == {tuple(face) for face in _bottom().tolist()}
    assert _normals_point_out(_solids(mesh))


class _MedArray(NamedTuple):
    values: list[int]

    def toNumPyArray(self) -> Any:  # noqa: N802 (MEDCoupling's name)
        return np.array(self.values)


class _MedCouplingUMesh(NamedTuple):
    """What a `MEDCouplingUMesh` has: on every Python and platform, as MEDCoupling's wheels aren't.

    Each cell is its type, then its points, in MED's order.
    """

    coords: Any
    cells: list[tuple[int, ...]]

    def getCoords(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedArray(self.coords)

    def getNodalConnectivity(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedArray([value for cell in self.cells for value in cell])

    def getNodalConnectivityIndex(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedArray(np.cumsum([0, *map(len, self.cells)]).tolist())

    def areCellsIncludedIn(  # noqa: N802 (MEDCoupling's name)
        self, other: Any, comparison: int
    ) -> tuple[bool, _MedArray]:
        """Get whether each cell of `other` is one of this mesh's, and its number or the count.

        MEDCoupling compares the cells of two meshes that share their points only.
        """
        assert other.coords is self.coords, "meshes does not share the same coords"
        numbers = [
            self.cells.index(cell) if cell in self.cells else len(self.cells)
            for cell in other.cells
        ]
        return all(number < len(self.cells) for number in numbers), _MedArray(numbers)


class _MedFileUMesh(NamedTuple):
    """What a `MEDFileUMesh` has: its levels, and the groups of each, in its numbers of cells."""

    coords: Any
    levels: dict[int, tuple[list[tuple[int, ...]], dict[str, list[int]]]]
    dimension: int = 3

    def getMeshDimension(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return self.dimension

    def getCoords(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedArray(self.coords)

    def getNonEmptyLevels(self) -> tuple[int, ...]:  # noqa: N802 (MEDCoupling's name)
        return tuple(self.levels)

    def getMeshAtLevel(self, level: int) -> _MedCouplingUMesh:  # noqa: N802 (MEDCoupling's name)
        return _MedCouplingUMesh(self.coords, self.levels[level][0])

    def getGroupsOnSpecifiedLev(self, level: int) -> list[str]:  # noqa: N802 (MEDCoupling's name)
        return list(self.levels[level][1])

    def getGroupArr(  # noqa: N802 (MEDCoupling's name)
        self, level: int, name: str, renumber: bool
    ) -> _MedArray:
        assert not renumber  # the numbers in the level
        return _MedArray(self.levels[level][1][name])


class _MedFieldArray(NamedTuple):
    values: Any
    infos: list[str]

    def toNumPyArray(self) -> Any:  # noqa: N802 (MEDCoupling's name)
        values = np.array(self.values)
        return values if values.dtype == np.float32 else values.astype(float)

    def getInfoOnComponents(self) -> list[str]:  # noqa: N802 (MEDCoupling's name)
        return self.infos


class _MedFieldMesh(NamedTuple):
    """What a field's mesh has when the field is on all the cells of a level: their count."""

    dimension: int
    cells: int

    def getMeshDimension(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return self.dimension

    def getNumberOfCells(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return self.cells

    # read only for a field on a part of a level's cells, which the tests read with MEDCoupling
    def getCoords(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        raise AssertionError

    def getNodalConnectivity(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        raise AssertionError

    def getNodalConnectivityIndex(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        raise AssertionError

    def areCellsIncludedIn(  # noqa: N802 (MEDCoupling's name)
        self, other: Any, comparison: int
    ) -> tuple[bool, _MedArray]:
        raise AssertionError

    def clone(self, deep: bool) -> _MedFieldMesh:
        raise AssertionError

    def setCoords(self, coords: Any) -> None:  # noqa: N802 (MEDCoupling's name)
        raise AssertionError


class _MedPartMesh:
    """What the mesh of a field on a part of a level's cells has: points, and these cells.

    Its points are a copy of the level's, as `ReadField` gives them.
    """

    def __init__(self, coords: Any, cells: list[tuple[int, ...]]) -> None:
        self.coords = copy.deepcopy(coords)
        self.cells = cells

    def getMeshDimension(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return 3

    def getNumberOfCells(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return len(self.cells)

    def getCoords(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedArray(self.coords)

    def getNodalConnectivity(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedCouplingUMesh(self.coords, self.cells).getNodalConnectivity()

    def getNodalConnectivityIndex(self) -> _MedArray:  # noqa: N802 (MEDCoupling's name)
        return _MedCouplingUMesh(self.coords, self.cells).getNodalConnectivityIndex()

    def areCellsIncludedIn(  # noqa: N802 (MEDCoupling's name)
        self, other: Any, comparison: int
    ) -> tuple[bool, _MedArray]:
        return _MedCouplingUMesh(self.coords, self.cells).areCellsIncludedIn(other, comparison)

    def clone(self, deep: bool) -> _MedPartMesh:
        assert not deep  # a copy that shares the cells: the app's mesh left as it is
        part = _MedPartMesh([], self.cells)
        part.coords = self.coords
        return part

    def setCoords(self, coords: Any) -> None:  # noqa: N802 (MEDCoupling's name)
        self.coords = coords.values


class _MedField(NamedTuple):
    """What a `MEDCouplingFieldDouble` has: its name, place, values, and its mesh.

    Without `part`, its mesh has the `cells` of a level: the 3 of level 0 in `_med_levels`.
    """

    name: str
    place: int
    values: Any
    infos: list[str]
    dimension: int = 3
    cells: int = 3
    part: Optional[_MedPartMesh] = None

    def getName(self) -> str:  # noqa: N802 (MEDCoupling's name)
        return self.name

    def getTypeOfField(self) -> int:  # noqa: N802 (MEDCoupling's name)
        return self.place

    def getArray(self) -> _MedFieldArray:  # noqa: N802 (MEDCoupling's name)
        return _MedFieldArray(self.values, self.infos)

    def getMesh(self) -> Union[_MedFieldMesh, _MedPartMesh]:  # noqa: N802 (MEDCoupling's name)
        return _MedFieldMesh(self.dimension, self.cells) if self.part is None else self.part


#: MEDCoupling's places of a field's values (`ON_*`)
_ON_CELLS, _ON_NODES, _ON_GAUSS_PT, _ON_GAUSS_NE = 0, 1, 2, 3
#: MEDCoupling's types of cells (`NORM_*`)
_POINT1, _SEG2, _TRI3, _QUAD4, _POLYGON, _TETRA4, _PYRA5, _TETRA10 = 0, 1, 3, 4, 5, 14, 15, 20


def test_a_medcoupling_mesh_gives_the_cells_of_its_levels_in_vtk_s_order_and_their_groups() -> None:
    points = [*_CUBE, (0.5, 0.5, 0.5)]
    volume: list[tuple[int, ...]] = [
        (_TETRA10, 0, 1, 6, 2, *[8] * 6),  # its corners in MED's order, then its mid-side points
        (_PYRA5, 0, 3, 2, 1, 8),
        (_TETRA4, 0, 1, 6, 2),
        (_POINT1, 5),
    ]
    faces: list[tuple[int, ...]] = [(_QUAD4, 0, 1, 2, 3), (_SEG2, 0, 4)]
    file_mesh = _MedFileUMesh(
        points,
        {
            0: (volume, {"apex": [1, 3], "tetrahedra": [0, 2], "edge": [2]}),
            -1: (faces, {"bottom": [0], "edge": [1]}),
            -3: ([(_POINT1, 7)], {"corner": [0]}),
        },
    )
    mesh = Mesh.from_medcoupling(file_mesh)
    assert list(mesh.cells) == [CellType.TETRA, CellType.PYRAMID, CellType.LINE, CellType.QUAD]
    assert mesh.cells[CellType.TETRA].tolist() == [[0, 1, 2, 6], [0, 1, 2, 6]]
    assert mesh.cells[CellType.PYRAMID].tolist() == [[0, 1, 2, 3, 8]]
    assert mesh.cells[CellType.LINE].tolist() == [[0, 4]]
    assert mesh.cells[CellType.QUAD].tolist() == [[0, 1, 2, 3]]
    groups = {name: numbers.tolist() for name, numbers in mesh.groups.items()}
    assert groups == {
        "apex": [2],
        "tetrahedra": [0, 1],
        "edge": [0, 3],
        "bottom": [4],
        "corner": [],
    }
    assert _normals_point_out(_solids(mesh))
    alone = Mesh.from_medcoupling(_MedCouplingUMesh(points, volume))
    assert alone.cells[CellType.PYRAMID].tolist() == [[0, 1, 2, 3, 8]]
    assert dict(alone.groups) == {}


@pytest.mark.parametrize(("code", "name"), [(_POLYGON, "NORM_POLYGON"), (22, "type 22")])
def test_a_medcoupling_mesh_of_cells_that_a_mesh_cannot_hold_raises(code: int, name: str) -> None:
    cells: list[tuple[int, ...]] = [(_TRI3, 0, 1, 2), (code, 0, 1, 2, 3)]
    with pytest.raises(ValueError, match=f"MEDCoupling's {name} cells"):
        Mesh.from_medcoupling(_MedCouplingUMesh(_POINTS, cells))


def _med_levels() -> _MedFileUMesh:
    """Get a MED file's mesh of a tetrahedron, a pyramid and a vertex, then a quad under them."""
    volume: list[tuple[int, ...]] = [(_TETRA4, 0, 1, 6, 2), (_PYRA5, 0, 3, 2, 1, 8), (_POINT1, 5)]
    faces: list[tuple[int, ...]] = [(_QUAD4, 0, 1, 2, 3)]
    return _MedFileUMesh([*_CUBE, (0.5, 0.5, 0.5)], {0: (volume, {}), -1: (faces, {})})


def test_a_medcoupling_field_has_values_on_the_nodes_or_on_its_level_s_cells_only() -> None:
    depl = _MedField("DEPL", _ON_NODES, np.ones((9, 3)), ["DX [m]", "DY [m]", "DZ [m]"])
    temp = _MedField("TEMP", _ON_CELLS, [1.0, 2.0, 3.0], [""])
    pres = _MedField("PRES", _ON_CELLS, [7.0], ["P [Pa]"], dimension=2, cells=1)
    mesh = Mesh.from_medcoupling(_med_levels(), fields=[depl, temp, pres])
    assert mesh.fields["DEPL"].on is FieldLocation.POINTS
    assert mesh.fields["DEPL"].component_names == ("DX", "DY", "DZ")
    assert mesh.fields["TEMP"].on is FieldLocation.CELLS
    assert _values(mesh, "TEMP") == [[1], [2], None]  # the vertex 3 left out, the quad without
    assert _values(mesh, "PRES") == [None, None, [7]]
    assert mesh.fields["PRES"].component_names == ("P",)
    assert mesh.fields["TEMP"].component_names == ("0",)  # no info: the default name
    alone = Mesh.from_medcoupling(
        _MedCouplingUMesh(_POINTS, [(_TRI3, 0, 1, 2), (_POINT1, 3), (_TRI3, 0, 1, 3)]),
        fields=[_MedField("P", _ON_CELLS, [4.0, 5.0, 6.0], ["P"])],
    )
    assert _values(alone, "P") == [[4], [6]]


def test_a_medcoupling_field_on_each_cell_s_nodes_keeps_its_corners_values_in_vtk_s_order() -> None:
    volume: list[tuple[int, ...]] = [
        (_TETRA10, 0, 1, 6, 2, *[8] * 6),  # its corners in MED's order, then its mid-side points
        (_PYRA5, 0, 3, 2, 1, 8),
        (_POINT1, 5),
    ]
    file_mesh = _MedFileUMesh(
        [*_CUBE, (0.5, 0.5, 0.5)], {0: (volume, {}), -1: ([(_QUAD4, 0, 1, 2, 3)], {})}
    )
    # the value at each node: its cell's number times 100, plus its place among the cell's nodes
    places = [range(10), range(5), range(1)]
    values = [
        [100.0 * cell + place, -place] for cell, nodes in enumerate(places) for place in nodes
    ]
    sief = _MedField("SIEF", _ON_GAUSS_NE, values, ["SIXX [Pa]", "SIYY [Pa]"])
    mesh = Mesh.from_medcoupling(file_mesh, fields=[sief])
    field = mesh.fields["SIEF"]
    assert field.on is FieldLocation.CORNERS
    assert field.component_names == ("SIXX", "SIYY")
    # MEDCoupling's types in order: the pyramid's before the tetrahedron's
    assert list(mesh.cells) == [CellType.PYRAMID, CellType.TETRA, CellType.QUAD]
    # the corners in VTK's order, without the mid-side points; the vertex left out; the quad of
    # the level under, without values
    assert _values(mesh, "SIEF") == [
        *([100.0 + place, -float(place)] for place in (0, 3, 2, 1, 4)),
        *([float(place), -float(place)] for place in (0, 1, 3, 2)),
        *[None] * 4,
    ]


#: the pyramid of level 0 in `_med_levels`
_PYRAMID: tuple[int, ...] = (_PYRA5, 0, 3, 2, 1, 8)


def test_a_medcoupling_field_on_a_part_of_a_level_s_cells_has_nan_on_the_others() -> None:
    part = _MedPartMesh(_med_levels().coords, [_PYRAMID])
    temp = _MedField("TEMP", _ON_CELLS, [7.0], [""], part=part)
    mesh = Mesh.from_medcoupling(_med_levels(), fields=[temp])
    assert _values(mesh, "TEMP") == [None, [7], None]  # the tetrahedron and the quad without
    assert part.coords == _med_levels().coords  # the app's mesh keeps its own points
    assert part.coords is not _med_levels().coords


def test_a_medcoupling_field_on_the_nodes_of_a_part_of_a_level_s_cells_follows_its_corners() -> (
    None
):
    part = _MedPartMesh(_med_levels().coords, [_PYRAMID])
    sief = _MedField("SIEF", _ON_GAUSS_NE, [[float(place)] for place in range(5)], [""], part=part)
    mesh = Mesh.from_medcoupling(_med_levels(), fields=[sief])
    # the tetrahedron without values, the pyramid's corners in VTK's order, the quad without
    assert _values(mesh, "SIEF") == [*[None] * 4, [0], [3], [2], [1], [4], *[None] * 4]


@pytest.mark.parametrize("kind", ["float32", "float64"])
def test_a_field_of_another_library_keeps_its_float32_beside_cells_without_a_value(
    kind: str,
) -> None:
    # the last block has no cell: its type, float64, says nothing
    blocks = [None, np.ones(1, kind), None, np.ones(2, kind), np.zeros(0)]
    part = _MedPartMesh(_med_levels().coords, [_PYRAMID])
    strain = _MedField("T", _ON_CELLS, np.ones(1, kind), [""], part=part)
    stress = _MedField("S", _ON_GAUSS_NE, np.ones((5, 1), kind), [""], part=part)
    # integers beside float32: float64, which holds both
    mixed = [None, np.ones(1, kind), np.zeros(1, "int32"), np.ones(2, kind), None]
    from_blocks = Mesh.from_meshlane(_meshio_with_data(cell_data={"T": blocks, "M": mixed}))
    from_levels = Mesh.from_medcoupling(_med_levels(), fields=[strain, stress])
    fields = [from_blocks.fields["T"], *from_levels.fields.values()]
    assert [field.values.dtype for field in fields] == [np.dtype(kind)] * 3
    assert all(np.isnan(field.values).any() for field in fields)
    assert from_blocks.fields["M"].values.dtype == np.float64


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            [
                _MedField(
                    "T", _ON_CELLS, [1.0], [""], part=_MedPartMesh(np.ones((9, 3)), [_PYRAMID])
                )
            ],
            "'T' on a part of the cells of level 0: its mesh has other points than level 0",
        ),
        (
            [
                _MedField(
                    "T",
                    _ON_CELLS,
                    [1.0],
                    [""],
                    part=_MedPartMesh(_med_levels().coords, [(_PYRA5, 0, 1, 2, 3, 8)]),
                )
            ],
            "'T' on cells that are not cells of level 0",
        ),
        (
            [_MedField("SIGM", _ON_GAUSS_PT, np.ones((9, 2)), ["SIXX", "SIYY"])],
            "'SIGM' of MEDCoupling's ON_GAUSS_PT values: give a field on the nodes, the cells or"
            " each cell's nodes",
        ),
        (
            # the tetrahedron's 4 nodes, the pyramid's 5 and the vertex's 1
            [_MedField("SIEF", _ON_GAUSS_NE, np.ones((9, 2)), ["SIXX", "SIYY"])],
            "'SIEF' of 9 values on the 10 nodes of the cells of level 0",
        ),
        (
            [_MedField("SIEF", _ON_GAUSS_NE, np.ones((4, 2)), [""] * 2, dimension=1)],
            "'SIEF' on the cells of level -2: the mesh has none",
        ),
        ([_MedField("F", 9, [1.0], [""])], "'F' of MEDCoupling's type 9 values"),
        (
            [_MedField("T", _ON_NODES, np.ones(9), [""])] * 2,
            "two fields named 'T': give each field its own name",
        ),
        (
            [_MedField("E", _ON_CELLS, [1.0], [""], dimension=1)],
            "'E' on the cells of level -2: the mesh has none",
        ),
        (
            [_MedField("T", _ON_CELLS, [1.0, 2.0], [""])],
            "'T' of 2 values on the 3 cells of level 0",
        ),
    ],
)
def test_a_medcoupling_field_that_a_mesh_cannot_hold_raises(
    fields: list[_MedField], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        Mesh.from_medcoupling(_med_levels(), fields=fields)


class _MedFileFieldMultiTS(NamedTuple):
    """What a `MEDFileFields` holds: a field of a file at each time step, not their values."""

    name: str

    def getName(self) -> str:  # noqa: N802 (MEDCoupling's name)
        return self.name


def test_the_fields_of_a_med_file_given_to_medcoupling_raise_with_how_to_read_them() -> None:
    file_fields: Any = [_MedFileFieldMultiTS("DEPL")]  # what iterating a MEDFileFields gives
    with pytest.raises(
        TypeError,
        match=r"of a _MedFileFieldMultiTS: give a MEDCouplingFieldDouble, such as ReadField\(",
    ):
        Mesh.from_medcoupling(_med_levels(), fields=file_fields)


def test_one_medcoupling_field_given_without_a_list_raises() -> None:
    # a real field is iterable, and gives a field of each of its cells
    field: Any = _MedField("TEMP", _ON_CELLS, [1.0, 2.0, 3.0], [""])
    with pytest.raises(TypeError, match=r"fields=, a field: give a list of fields, \[field\]"):
        Mesh.from_medcoupling(_med_levels(), fields=field)


def test_a_medcoupling_group_of_cells_outside_its_level_raises() -> None:
    # the cell 1 of the volumes would be the triangle, the cell 1 of the mesh
    levels: dict[int, tuple[list[tuple[int, ...]], dict[str, list[int]]]] = {
        0: ([(_TETRA4, 0, 1, 2, 3)], {"apex": [1]}),
        -1: ([(_TRI3, 0, 1, 2)], {}),
    }
    with pytest.raises(ValueError, match="'apex' of cells outside the 1 cells of level 0"):
        Mesh.from_medcoupling(_MedFileUMesh(_POINTS, levels))


def _write_med_block(
    mc: Any, path: str, *, pyramids: bool = True
) -> tuple[Any, list[tuple[int, ...]]]:
    """Write the row of cubes of `_mixed_block` and the quads under it in a MED file at `path`.

    Get the mesh of the cubes, and its cells in the file's order, each with its points in VTK's
    order. Without `pyramids`, the last cube is left empty.
    """
    points, cells = _mixed_block()
    if not pyramids:
        del cells[CellType.PYRAMID]
    types = {
        CellType.TETRA: mc.NORM_TETRA4,
        CellType.PYRAMID: mc.NORM_PYRA5,
        CellType.WEDGE: mc.NORM_PENTA6,
        CellType.HEXAHEDRON: mc.NORM_HEXA8,
    }
    # the corners in MED's order, which MEDCoupling checks below
    med_corners = {
        CellType.TETRA: [0, 1, 3, 2],
        CellType.PYRAMID: [0, 3, 2, 1, 4],
        CellType.WEDGE: [3, 4, 5, 0, 1, 2],
        CellType.HEXAHEDRON: [4, 5, 6, 7, 0, 1, 2, 3],
    }
    coords = mc.DataArrayDouble(np.ascontiguousarray(points))
    volume = mc.MEDCouplingUMesh("block", 3)
    volume.setCoords(coords)
    volume.allocateCells()
    order: list[tuple[int, ...]] = []
    for kind in sorted(cells, key=types.__getitem__):  # a MED file's order: by type
        for cell, med_cell in zip(cells[kind].tolist(), cells[kind][:, med_corners[kind]].tolist()):
            volume.insertNextCell(types[kind], med_cell)
            order.append(tuple(cell))
    volume.finishInsertingCells()
    faces = mc.MEDCouplingUMesh("block", 2)
    faces.setCoords(coords)
    faces.allocateCells()
    for quad in _bottom().tolist():
        faces.insertNextCell(mc.NORM_QUAD4, quad)
    faces.finishInsertingCells()
    file_mesh = mc.MEDFileUMesh()
    file_mesh.setMeshAtLevel(0, volume)
    file_mesh.setMeshAtLevel(-1, faces)
    bottom = mc.DataArrayInt([0, 1, 2, 3])  # a NumPy array must have its width: 32 bits on Windows
    bottom.setName("bottom")
    file_mesh.setGroupsAtLevel(-1, [bottom])
    file_mesh.write(path, 2)
    return volume, order


def test_a_med_file_read_with_medcoupling_keeps_its_cells_their_order_and_its_face_group(
    tmp_path: Path,
) -> None:
    mc = pytest.importorskip("medcoupling")
    _points, cells = _mixed_block()
    path = str(tmp_path / "block.med")
    volume, _order = _write_med_block(mc, path)
    absolute = False  # signed volumes: positive for a cell in MED's order
    assert (volume.getMeasureField(absolute).getArray().toNumPyArray() > 0).all()

    mesh = Mesh.from_medcoupling(mc.MEDFileUMesh.New(path))
    assert _same_cells(mesh, {**cells, CellType.QUAD: _bottom()})
    assert _rows(mesh, mesh.groups["bottom"]) == {tuple(face) for face in _bottom().tolist()}
    assert _normals_point_out(_solids(mesh))
    assert _same_cells(Mesh.from_medcoupling(volume), cells)


def _read_with_medcoupling(path: str) -> tuple[Mesh, str, Optional[str]]:
    mc = pytest.importorskip("medcoupling")
    file_mesh = mc.MEDFileUMesh.New(path)
    # the two ways that the user guide shows: a field of a MEDFileFields on the mesh read once,
    # and ReadField
    fields = [
        mc.MEDFileFields.New(path)["TEMP"][1].field(file_mesh),
        mc.ReadField(path, "DEPL", 0, -1),
    ]
    return Mesh.from_medcoupling(file_mesh, fields=fields), "TEMP", "DEPL"


def _read_with_meshlane(path: str) -> tuple[Mesh, str, Optional[str]]:
    meshlane = pytest.importorskip("meshlane")
    pytest.importorskip("h5py")
    # a field of one step keeps its name, the others take their step's index and time
    return Mesh.from_meshlane(meshlane.read(path)), "TEMP[1] - 1.5", "DEPL"


def _read_with_mefikit(path: str) -> tuple[Mesh, str, Optional[str]]:
    mf = pytest.importorskip("mefikit")
    # mefikit's reader leaves out the fields on the nodes
    return Mesh.from_mefikit(mf.MedFile.read(path)["block"]), "TEMP_step_1_time_1.5", None


@pytest.mark.parametrize("read", [_read_with_medcoupling, _read_with_meshlane, _read_with_mefikit])
def test_a_med_result_file_gives_its_fields_on_the_cells_that_have_them(
    tmp_path: Path, read: Callable[[str], tuple[Mesh, str, Optional[str]]]
) -> None:
    mc = pytest.importorskip("medcoupling")  # writes the file
    path = str(tmp_path / "result.med")
    volume, order = _write_med_block(mc, path, pyramids=False)  # mefikit has none
    for iteration, time in ((0, 0.0), (1, 1.5)):
        temp = mc.MEDCouplingFieldDouble(mc.ON_CELLS, mc.ONE_TIME)
        temp.setName("TEMP")
        temp.setMesh(volume)
        temp.setTime(time, iteration, -1)
        values = mc.DataArrayDouble(100.0 * iteration + np.arange(float(len(order))))
        values.setInfoOnComponents(["T [K]"])
        temp.setArray(values)
        mc.WriteFieldUsingAlreadyWrittenMesh(path, temp)
    depl = mc.MEDCouplingFieldDouble(mc.ON_NODES, mc.ONE_TIME)
    depl.setName("DEPL")
    depl.setMesh(volume)
    depl.setTime(0.0, 0, -1)
    displacements = mc.DataArrayDouble(2 * volume.getCoords().toNumPyArray())
    displacements.setInfoOnComponents(["DX [m]", "DY [m]", "DZ [m]"])
    depl.setArray(displacements)
    mc.WriteFieldUsingAlreadyWrittenMesh(path, depl)

    mesh, temp_name, depl_name = read(path)
    cells = [tuple(cell) for indices in mesh.cells.values() for cell in indices.tolist()]
    by_cell = dict(zip(cells, _values(mesh, temp_name)))
    # the second step's values on the cubes, in the file's order, and none on the quads
    expected = {cell: [100.0 + position] for position, cell in enumerate(order)}
    assert by_cell == {**expected, **{tuple(face): None for face in _bottom().tolist()}}
    assert mesh.fields[temp_name].on is FieldLocation.CELLS
    if depl_name is not None:
        assert mesh.fields[depl_name].on is FieldLocation.POINTS
        assert mesh.fields[depl_name].values.tolist() == (2 * mesh.points).tolist()
        assert mesh.fields[depl_name].component_names == ("DX", "DY", "DZ")
        assert mesh.fields[temp_name].component_names == ("T",)


def test_a_med_file_s_field_on_each_cell_s_nodes_read_with_medcoupling_follows_the_corners(
    tmp_path: Path,
) -> None:
    mc = pytest.importorskip("medcoupling")
    path = str(tmp_path / "result.med")
    volume, order = _write_med_block(mc, path)
    connectivity = volume.getNodalConnectivity().toNumPyArray()
    index = volume.getNodalConnectivityIndex().toNumPyArray()
    # at each node of each cell, in MED's order: the cell's place in the file times 1000, plus
    # the node's point
    values = np.concatenate(
        [
            1000.0 * cell + connectivity[index[cell] + 1 : index[cell + 1]]
            for cell in range(len(index) - 1)
        ]
    )
    sief = mc.MEDCouplingFieldDouble(mc.ON_GAUSS_NE, mc.ONE_TIME)
    sief.setName("SIEF")
    sief.setMesh(volume)
    sief.setTime(0.0, 0, -1)
    sief.setArray(mc.DataArrayDouble(values))
    mc.WriteFieldUsingAlreadyWrittenMesh(path, sief)

    mesh = Mesh.from_medcoupling(
        mc.MEDFileUMesh.New(path), fields=[mc.ReadField(path, "SIEF", 0, -1)]
    )
    cells = [tuple(cell) for indices in mesh.cells.values() for cell in indices.tolist()]
    corners = iter(mesh.fields["SIEF"].values.tolist())
    by_cell = {cell: [next(corners) for _point in cell] for cell in cells}
    # each corner's value at its cell's own point, the cubes' in VTK's order; none on the quads
    expected = {
        cell: [1000.0 * place + point for point in cell] for place, cell in enumerate(order)
    }
    assert {cell: by_cell[cell] for cell in expected} == expected
    assert all(np.isnan(by_cell[tuple(face)]).all() for face in _bottom().tolist())


def _write_med_profile_field(
    mc: Any, path: str, place: int, profile: list[int], values: Any
) -> None:
    """Write the field "PART" at `place` on the cells of level 0 that `profile` lists."""
    file_mesh = mc.MEDFileUMesh.New(path)
    volume = file_mesh.getMeshAtLevel(0)
    field = mc.MEDCouplingFieldDouble(place, mc.ONE_TIME)
    field.setName("PART")
    field.setTime(0.0, 0, -1)
    keep_points = True  # MED's profile: the cells of the level, on its points
    part = volume.buildPartOfMySelf(profile, keep_points)
    part.setName(volume.getName())
    field.setMesh(part)
    field.setArray(mc.DataArrayDouble(np.asarray(values, dtype=float)))
    numbers = mc.DataArrayInt(profile)
    numbers.setName("profile")
    file_field = mc.MEDFileField1TS()
    file_field.setFieldProfile(field, file_mesh, 0, numbers)
    file_field.write(path, 0)


def _read_part_on_the_mesh(mc: Any, path: str) -> Any:
    return mc.MEDFileFields.New(path)["PART"][0].field(mc.MEDFileUMesh.New(path))


def _read_part_alone(mc: Any, path: str) -> Any:
    # ReadField gives the field's mesh a copy of the level's points
    return mc.ReadField(path, "PART", 0, -1)


@pytest.mark.parametrize("read", [_read_part_on_the_mesh, _read_part_alone])
def test_a_med_file_s_field_on_a_part_of_a_level_s_cells_has_nan_on_the_others(
    tmp_path: Path, read: Callable[[Any, str], Any]
) -> None:
    mc = pytest.importorskip("medcoupling")
    path = str(tmp_path / "result.med")
    _volume, order = _write_med_block(mc, path)
    # two cells after the first, in another order than the file's
    _write_med_profile_field(mc, path, mc.ON_CELLS, [5, 2], [[50.0], [20.0]])

    mesh = Mesh.from_medcoupling(mc.MEDFileUMesh.New(path), fields=[read(mc, path)])
    assert mesh.fields["PART"].on is FieldLocation.CELLS
    cells = [tuple(cell) for indices in mesh.cells.values() for cell in indices.tolist()]
    by_cell = dict(zip(cells, _values(mesh, "PART")))
    expected = dict.fromkeys(by_cell)
    expected[order[5]], expected[order[2]] = [50.0], [20.0]
    assert by_cell == expected


@pytest.mark.parametrize("read", [_read_part_on_the_mesh, _read_part_alone])
def test_a_med_file_s_field_on_the_nodes_of_a_part_of_a_level_s_cells_follows_their_corners(
    tmp_path: Path, read: Callable[[Any, str], Any]
) -> None:
    mc = pytest.importorskip("medcoupling")
    path = str(tmp_path / "result.med")
    volume, order = _write_med_block(mc, path)
    connectivity = volume.getNodalConnectivity().toNumPyArray()
    index = volume.getNodalConnectivityIndex().toNumPyArray()
    profile = [9, 3]
    # at each node of each cell of the profile, in MED's order: the node's point
    values = np.concatenate([connectivity[index[cell] + 1 : index[cell + 1]] for cell in profile])
    _write_med_profile_field(mc, path, mc.ON_GAUSS_NE, profile, values)

    mesh = Mesh.from_medcoupling(mc.MEDFileUMesh.New(path), fields=[read(mc, path)])
    assert mesh.fields["PART"].on is FieldLocation.CORNERS
    cells = [tuple(cell) for indices in mesh.cells.values() for cell in indices.tolist()]
    corners = iter(mesh.fields["PART"].values.tolist())
    by_cell = {cell: [next(corners) for _point in cell] for cell in cells}
    # each corner's value at its cell's own point, in VTK's order; NaN on the other cells
    assert {cell: by_cell[cell] for cell in (order[9], order[3])} == {
        cell: [float(point) for point in cell] for cell in (order[9], order[3])
    }
    others = set(cells) - {order[9], order[3]}
    assert all(np.isnan(by_cell[cell]).all() for cell in others)


def test_a_structured_medcoupling_mesh_and_a_line_s_points_give_their_cells_and_groups(
    tmp_path: Path,
) -> None:
    mc = pytest.importorskip("medcoupling")
    axis = mc.DataArrayDouble([0.0, 1.0, 2.0])
    line = mc.MEDCouplingCMesh("line")
    line.setCoords(axis)  # its points: one coordinate each
    mesh = Mesh.from_medcoupling(line)
    assert mesh.points.tolist() == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
    assert mesh.cells[CellType.LINE].tolist() == [[0, 1], [1, 2]]
    grid = mc.MEDCouplingCMesh("grid")
    grid.setCoords(axis, axis)
    file_mesh = mc.MEDFileCMesh.New()
    file_mesh.setMesh(grid)
    corner = mc.DataArrayInt([3])
    corner.setName("corner")
    file_mesh.setGroupsAtLevel(0, [corner])
    path = str(tmp_path / "grid.med")
    file_mesh.write(path, 2)

    mesh = Mesh.from_medcoupling(mc.MEDFileCMesh.New(path))
    assert len(mesh.cells[CellType.QUAD]) == 4
    corner_cell = mesh.cells[CellType.QUAD][mesh.groups["corner"]]
    assert sorted(map(tuple, mesh.points[corner_cell[0]].tolist())) == [
        (1, 1, 0),
        (1, 2, 0),
        (2, 1, 0),
        (2, 2, 0),
    ]


class _MefikitGroup(NamedTuple):
    numbers: dict[str, list[int]]

    def ids(self) -> dict[str, list[int]]:
        return self.numbers


class _MefikitField(NamedTuple):
    per_block: dict[str, Any]

    def values(self) -> dict[str, Any]:
        return self.per_block


class _MefikitUMesh(NamedTuple):
    """What a mefikit `UMesh` has: on every Python, as mefikit needs 3.10."""

    points: Any
    cell_blocks: dict[str, Any]
    groups: dict[str, _MefikitGroup]
    fields: Mapping[str, _MefikitField] = MappingProxyType({})

    def coords(self) -> Any:
        return self.points

    def blocks(self) -> dict[str, Any]:
        return self.cell_blocks


def test_a_mefikit_mesh_gives_its_blocks_corners_and_groups_and_skips_vertices() -> None:
    blocks = {
        "VERTEX": [[5]],
        "HEX8": [list(range(8))],
        "TRI6": [[0, 1, 2, 8, 8, 8]],  # its corners, then its mid-side points
        "TET4": [list(_TETRAHEDRA[0])],
        "QUAD4": [[0, 1, 2, 3]],
    }
    groups = {
        "base": _MefikitGroup({"QUAD4": [0], "VERTEX": [0]}),
        "solids": _MefikitGroup({"TET4": [0], "HEX8": [0]}),
    }
    mesh = Mesh.from_mefikit(_MefikitUMesh([*_CUBE, (0.5, 0.5, 0.5)], blocks, groups))
    assert list(mesh.cells) == [
        CellType.HEXAHEDRON,
        CellType.TRIANGLE,
        CellType.TETRA,
        CellType.QUAD,
    ]
    assert mesh.cells[CellType.TRIANGLE].tolist() == [[0, 1, 2]]
    assert mesh.cells[CellType.TETRA].tolist() == [list(_TETRAHEDRA[0])]
    assert mesh.groups["base"].tolist() == [3]
    assert mesh.groups["solids"].tolist() == [0, 2]


def test_a_mefikit_mesh_s_fields_follow_its_cells_without_values_on_a_block_that_has_none() -> None:
    blocks = {"VERTEX": [[3]], "TRI3": [[0, 1, 2]], "TET4": [[0, 1, 2, 3]], "QUAD4": [[0, 1, 2, 3]]}
    fields = {
        "F": _MefikitField({"VERTEX": [[9.0, 9.0]], "TET4": [[3.0, 4.0]], "TRI3": [[1.0, 2.0]]}),
        "label": _MefikitField({"TRI3": ["a"]}),
    }
    mesh = Mesh.from_mefikit(_MefikitUMesh(_POINTS, blocks, {}, fields))
    assert list(mesh.fields) == ["F"]
    assert mesh.fields["F"].on is FieldLocation.CELLS
    assert _values(mesh, "F") == [[1, 2], [3, 4], None]


@pytest.mark.parametrize("kind", ["PGON", "PHED"])
def test_a_mefikit_mesh_of_cells_that_a_mesh_cannot_hold_raises(kind: str) -> None:
    blocks = {"TRI3": [[0, 1, 2]], kind: ([0, 1, 2], [3])}
    with pytest.raises(ValueError, match=f"mefikit's {kind} cells"):
        Mesh.from_mefikit(_MefikitUMesh(_POINTS, blocks, {}))


def test_a_mefikit_mesh_keeps_its_cells_their_order_and_its_groups() -> None:
    mf = pytest.importorskip("mefikit")
    points, cells = _mixed_block()
    del cells[CellType.PYRAMID]  # mefikit has no pyramids
    names = {CellType.HEXAHEDRON: "HEX8", CellType.TETRA: "TET4", CellType.WEDGE: "WEDGE6"}
    umesh = mf.UMesh(points)
    umesh.add_regular_block("VERTEX", np.array([[20]], dtype=np.uint64))
    for kind, indices in cells.items():
        umesh.add_regular_block(names[kind], indices.astype(np.uint64))
    umesh.add_regular_block("QUAD4", _bottom().astype(np.uint64))
    umesh.groups["bottom"] = {"QUAD4": range(4)}
    umesh.groups["wedges"] = {"WEDGE6": [0, 1], "VERTEX": [0]}
    # signed: positive for a cell in mefikit's order
    assert all((umesh.measure()[name] > 0).all() for name in names.values())

    mesh = Mesh.from_mefikit(umesh)
    assert _same_cells(mesh, {**cells, CellType.QUAD: _bottom()})
    assert _rows(mesh, mesh.groups["bottom"]) == {tuple(face) for face in _bottom().tolist()}
    wedges = {tuple(cell) for cell in cells[CellType.WEDGE].tolist()}
    assert _rows(mesh, mesh.groups["wedges"]) == wedges  # without the vertex
    assert _normals_point_out(_solids(mesh))


#: VTK's types of cells
_VTK_VERTEX, _VTK_TRIANGLE, _VTK_POLYGON, _VTK_PIXEL, _VTK_VOXEL, _VTK_WEDGE = 1, 5, 7, 8, 11, 13
_VTK_QUAD, _VTK_HEXAHEDRON, _VTK_QUADRATIC_TETRA, _VTK_LAGRANGE_CURVE = 9, 12, 24, 68


def _grid_of_rows(points: Any, rows: list[tuple[int, Sequence[int]]]) -> Any:
    """Get VTK's grid of the cells `rows`, each its VTK type and its points, in order."""
    from vtkmodules.vtkCommonCore import vtkPoints  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkCommonDataModel import vtkUnstructuredGrid  # noqa: PLC0415 (VTK's)

    vtk_points = vtkPoints()
    vtk_points.SetDataTypeToDouble()
    for point in points:
        vtk_points.InsertNextPoint(point)
    grid = vtkUnstructuredGrid()
    grid.SetPoints(vtk_points)
    for cell_type, cell in rows:
        grid.InsertNextCell(cell_type, len(cell), cell)
    return grid


def test_a_vtk_grid_keeps_its_cells_corners_and_order_and_its_groups() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    points = [*_CUBE, (0.5, 0.5, 0.5)]
    rows: list[tuple[int, Sequence[int]]] = [
        (_VTK_VOXEL, [0, 1, 3, 2, 4, 5, 7, 6]),  # along x, then y, then z
        (_VTK_VERTEX, [8]),
        (_VTK_TRIANGLE, [0, 1, 2]),
        (_VTK_QUADRATIC_TETRA, [*_TETRAHEDRA[0], *[8] * 6]),
        (_VTK_PIXEL, [0, 1, 3, 2]),  # along x, then y
        (_VTK_TRIANGLE, [0, 2, 3]),
        (_VTK_LAGRANGE_CURVE, [0, 1]),  # of two orders: cells of one type and two sizes
        (_VTK_LAGRANGE_CURVE, [1, 2, 8]),
    ]
    grid = _grid_of_rows(points, rows)
    chosen = np.array([1, 1, 0, 0, 0, 1, 0, 1], dtype=np.uint8)
    grid.GetCellData().AddArray(_vtk_array(chosen, "chosen"))
    grid.GetCellData().AddArray(_vtk_array(np.arange(8), "level"))
    grid.GetPointData().AddArray(_vtk_array(np.arange(9.0), "T"))
    grid.GetPointData().AddArray(_vtk_array(np.ones(9), "vtkValidPointMask"))
    mesh = Mesh.from_vtk(grid, groups=["chosen"])
    assert list(mesh.cells) == [
        CellType.TRIANGLE,
        CellType.QUAD,
        CellType.HEXAHEDRON,
        CellType.TETRA,
        CellType.LINE,
    ]
    assert mesh.cells[CellType.QUAD].tolist() == [[0, 1, 2, 3]]
    assert mesh.cells[CellType.HEXAHEDRON].tolist() == [list(range(8))]
    assert mesh.cells[CellType.TETRA].tolist() == [list(_TETRAHEDRA[0])]
    assert mesh.cells[CellType.LINE].tolist() == [[0, 1], [1, 2]]
    # the second triangle, the voxel and the second curve
    assert mesh.groups["chosen"].tolist() == [1, 3, 6]
    # the numbers, not the group's 0s and 1s nor VTK's own arrays
    assert list(mesh.fields) == ["T", "level"]
    assert mesh.fields["T"].values.tolist() == list(range(9))
    assert mesh.fields["level"].values.tolist() == [2, 5, 4, 0, 3, 6, 7]  # the vertex 1 left out
    with pytest.raises(TypeError, match=r"give a list of names, \['chosen'\]"):
        Mesh.from_vtk(grid, groups="chosen")


@pytest.mark.parametrize(("code", "name"), [(_VTK_POLYGON, "polygon"), (41, "type 41")])
def test_a_vtk_grid_of_cells_that_a_mesh_cannot_hold_raises(code: int, name: str) -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    grid = _grid_of_rows(_POINTS, [(_VTK_TRIANGLE, [0, 1, 2]), (code, [0, 1, 2, 3])])
    with pytest.raises(ValueError, match=rf"VTK's {name} cells: .* triangulate\(\) of a PyVista"):
        Mesh.from_vtk(grid)


def test_a_vtk_grid_turns_its_wedges_of_vtk_9_6_s_order_outward() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    # the second wedge in VTK 9.6's order: each of its triangles turned the other way
    turned = [_WEDGES[1][corner] for corner in (0, 2, 1, 3, 5, 4)]
    grid = _grid_of_rows(_CUBE, [(_VTK_WEDGE, _WEDGES[0]), (_VTK_WEDGE, turned)])
    mesh = Mesh.from_vtk(grid)
    assert mesh.cells[CellType.WEDGE].tolist() == [list(wedge) for wedge in _WEDGES]
    assert _normals_point_out(mesh)


def test_pyvista_s_grid_image_and_polygons_give_their_cells_in_vtk_s_order_or_raise() -> None:
    pv = pytest.importorskip("pyvista")
    points, cells = _mixed_block()
    # a quadratic tetrahedron too, its mid-side points after the block's
    tetra = cells[CellType.TETRA][0]
    middles = (points[tetra[[0, 1, 2, 0, 1, 2]]] + points[tetra[[1, 2, 0, 3, 3, 3]]]) / 2
    quadratic = [*tetra.tolist(), *range(len(points), len(points) + 6)]
    types = {
        CellType.HEXAHEDRON: pv.CellType.HEXAHEDRON,
        CellType.TETRA: pv.CellType.TETRA,
        CellType.WEDGE: pv.CellType.WEDGE,
        CellType.PYRAMID: pv.CellType.PYRAMID,
    }
    # the kinds mixed: a pyramid first, the quadratic tetrahedron and the quads last
    rows = [(types[kind], cell) for kind, indices in cells.items() for cell in indices.tolist()]
    rows = [rows[-1], *rows[:-1], (pv.CellType.QUADRATIC_TETRA, quadratic)]
    rows += [(pv.CellType.QUAD, face) for face in _bottom().tolist()]
    grid = pv.UnstructuredGrid(
        np.concatenate([[len(cell), *cell] for _type, cell in rows]),
        np.array([cell_type for cell_type, _cell in rows], dtype=np.uint8),
        np.concatenate([points, middles]),
    )
    grid.cell_data["bottom"] = np.array([cell_type == pv.CellType.QUAD for cell_type, _ in rows])
    assert _vtk_valid(grid)  # in VTK's order

    # a PyVista grid is a VTK grid, its booleans VTK's 0s and 1s
    mesh = Mesh.from_vtk(grid, groups=["bottom"])
    tetrahedra = np.concatenate([cells[CellType.TETRA], [tetra]])
    assert _same_cells(mesh, {**cells, CellType.TETRA: tetrahedra, CellType.QUAD: _bottom()})
    assert len(mesh.cells[CellType.TETRA]) == 7  # the quadratic one too
    assert _rows(mesh, mesh.groups["bottom"]) == {tuple(face) for face in _bottom().tolist()}
    assert _normals_point_out(_solids(mesh))
    voxels = Mesh.from_vtk(pv.ImageData(dimensions=(3, 2, 2)))
    assert list(Mesh.from_vtk(pv.MultiBlock({"block": grid})).groups) == ["block"]
    assert len(voxels.cells[CellType.HEXAHEDRON]) == 2
    assert _vtk_valid(_vtk_grid(voxels))
    assert _normals_point_out(voxels)
    corners = [(0, 0, 0), (1, 0, 0), (1.5, 1, 0), (0.5, 1.5, 0), (-0.5, 1, 0)]
    pentagon = pv.PolyData(np.array(corners, dtype=float), faces=[5, 0, 1, 2, 3, 4])
    with pytest.raises(ValueError, match="VTK's polygon cells"):
        Mesh.from_vtk(pentagon)
    assert len(Mesh.from_vtk(pentagon.triangulate()).cells[CellType.TRIANGLE]) == 3


def test_pyvista_s_cells_of_higher_order_keep_their_corners_in_vtk_s_order() -> None:
    pv = pytest.importorskip("pyvista")
    from vtkmodules.vtkFiltersSources import vtkCellTypeSource  # noqa: PLC0415 (VTK's)

    def cells_of(cell_type: int, order: int) -> Any:
        source = vtkCellTypeSource()
        source.SetCellType(cell_type)
        source.SetCellOrder(order)
        source.SetBlocksDimensions(1, 1, 1)
        source.Update()
        return pv.wrap(source.GetOutput())

    # the types that VTK's source makes: cubic lines, triquadratic pyramids, and Lagrange and
    # Bezier cells, each of two orders in the grid
    grids = [cells_of(cell_type, 2) for cell_type in (35, 37)]
    grids += [
        cells_of(cell_type, order)
        for cell_type in (68, 69, 70, 71, 72, 73, 75, 76, 77, 78, 79, 80)
        for order in (2, 3)
    ]
    grid = pv.merge(grids, merge_points=False)
    mesh = Mesh.from_vtk(grid)
    assert mesh.cell_count == grid.n_cells
    assert _vtk_valid(_vtk_grid(mesh))
    assert _normals_point_out(_solids(mesh))


def _vtk_array(values: Any, name: str) -> Any:
    """Get VTK's array of `values`, named `name`."""
    from vtkmodules.util.numpy_support import numpy_to_vtk  # noqa: PLC0415 (VTK: skipped without)

    array = numpy_to_vtk(np.asarray(values), deep=True)
    array.SetName(name)
    return array


def test_a_vtk_grid_gives_its_cells_its_groups_of_0s_and_1s_and_its_arrays_of_numbers() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    from vtkmodules.util.numpy_support import numpy_to_vtk  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkCommonCore import vtkBitArray, vtkStringArray  # noqa: PLC0415 (VTK's)

    points, cells = _mixed_block()
    # cells of 8, 4, 6, 5 and 4 points: each starts where the one before ends
    source = Mesh(points, {**cells, CellType.QUAD: _bottom()})
    grid = _vtk_grid(source)
    count = grid.GetNumberOfCells()
    quads = len(_bottom())
    bottom = np.array([0] * (count - quads) + [1] * quads, dtype=np.uint8)
    names = vtkStringArray()
    names.SetName("name")
    # a mask of bits, true on the first cell
    first = vtkBitArray()
    first.SetName("first")
    for number in range(count):
        names.InsertNextValue("cell")
        first.InsertNextValue(number == 0)
    cell_data = grid.GetCellData()
    for array in (
        _vtk_array(bottom, "bottom"),
        _vtk_array(np.arange(count) % 3, "kind"),
        _vtk_array(np.arange(count, dtype=float), "level"),
        names,
        first,
        numpy_to_vtk(np.zeros(count), deep=True),  # without a name
    ):
        cell_data.AddArray(array)
    grid.GetPointData().AddArray(_vtk_array(points[:, 2], "T"))
    # a `vtkFloatArray`, as most VTK files hold
    grid.GetPointData().AddArray(_vtk_array(points[:, 0].astype("float32"), "bottom"))

    mesh = Mesh.from_vtk(grid, groups=["bottom", "first"])
    assert _same_cells(mesh, {**cells, CellType.QUAD: _bottom()})
    assert _rows(mesh, mesh.groups["bottom"]) == {tuple(face) for face in _bottom().tolist()}
    assert _rows(mesh, mesh.groups["first"]) == {
        tuple(next(iter(source.cells.values()))[0].tolist())
    }
    # the named numbers, not the group's 0s and 1s nor the names; a point array of the group's
    # name is a field
    assert list(mesh.fields) == ["T", "bottom", "kind", "level"]
    assert mesh.fields["T"].values.tolist() == points[:, 2].tolist()
    assert mesh.fields["bottom"].values.tolist() == points[:, 0].tolist()
    assert mesh.fields["bottom"].values.dtype == np.float32
    # each cell's value: its number in the grid
    rows = [cell for indices in source.cells.values() for cell in indices.tolist()]
    shown = [cell for indices in mesh.cells.values() for cell in indices.tolist()]
    assert [rows[int(level)] for level in mesh.fields["level"].values] == shown
    with pytest.raises(ValueError, match="'kind' of int64 cell data: give booleans, or 0s and 1s"):
        Mesh.from_vtk(grid, groups=["kind"])
    with pytest.raises(
        ValueError, match="group 'T': the arrays of the cell data are 'bottom', 'kind'"
    ):
        Mesh.from_vtk(grid, groups=["T"])
    cell_data.AddArray(_vtk_array(np.zeros((count, 2), dtype=np.uint8), "pairs"))
    with pytest.raises(ValueError, match=rf"'pairs' of cell data of shape \({count}, 2\)"):
        Mesh.from_vtk(grid, groups=["pairs"])


def test_vtk_s_other_datasets_become_grids_and_its_polygons_raise() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    from vtkmodules.vtkCommonCore import vtkPoints  # noqa: PLC0415 (VTK's)
    from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (VTK's)
        vtkCellArray,
        vtkImageData,
        vtkPolyData,
        vtkUnstructuredGrid,
    )

    image = vtkImageData()
    image.SetDimensions(3, 2, 2)
    image.GetPointData().AddArray(_vtk_array(np.arange(12.0), "T"))
    voxels = Mesh.from_vtk(image)
    assert len(voxels.cells[CellType.HEXAHEDRON]) == 2
    assert _normals_point_out(voxels)
    assert voxels.fields["T"].values.tolist() == list(range(12))
    empty = Mesh.from_vtk(vtkUnstructuredGrid())
    assert (empty.points.shape, empty.cell_count) == ((0, 3), 0)
    corners = vtkPoints()
    for corner in [(0, 0, 0), (1, 0, 0), (1.5, 1, 0), (0.5, 1.5, 0), (-0.5, 1, 0)]:
        corners.InsertNextPoint(corner)
    faces = vtkCellArray()
    faces.InsertNextCell(5, range(5))
    pentagon = vtkPolyData()
    pentagon.SetPoints(corners)
    pentagon.SetPolys(faces)
    with pytest.raises(ValueError, match="VTK's polygon cells"):
        Mesh.from_vtk(pentagon)


def _cube_at(
    x: float, *, points: Optional[dict[str, Any]] = None, cells: Optional[dict[str, Any]] = None
) -> Any:
    """Get VTK's grid of a unit cube from `x`, its field T the x of each point, and more arrays."""
    corners = np.array(_CUBE, dtype=float) + np.array([x, 0, 0])
    grid = _grid_of_rows(corners.tolist(), [(_VTK_HEXAHEDRON, range(8))])
    for name, values in {"T": corners[:, 0], **(points or {})}.items():
        grid.GetPointData().AddArray(_vtk_array(values, name))
    for name, values in (cells or {}).items():
        grid.GetCellData().AddArray(_vtk_array(values, name))
    return grid


def _blocks(blocks: Sequence[tuple[Optional[str], Any]], *, is_collection: bool = False) -> Any:
    """Get VTK's dataset of `blocks`, each its name, None without one, and its data."""
    from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (VTK's)
        vtkCompositeDataSet,
        vtkMultiBlockDataSet,
        vtkPartitionedDataSetCollection,
    )

    dataset: Any = vtkPartitionedDataSetCollection() if is_collection else vtkMultiBlockDataSet()
    for index, (name, block) in enumerate(blocks):
        if is_collection:
            dataset.SetPartition(index, 0, block)
        else:
            dataset.SetBlock(index, block)
        if name is not None:
            dataset.GetMetaData(index).Set(vtkCompositeDataSet.NAME(), name)
    return dataset


def _group_sizes(mesh: Mesh) -> dict[str, int]:
    return {name: len(numbers) for name, numbers in mesh.groups.items()}


@pytest.mark.parametrize("is_collection", [False, True])
def test_vtk_s_blocks_become_groups_that_share_their_points(*, is_collection: bool) -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    face = _grid_of_rows([_CUBE[corner] for corner in (0, 3, 7, 4)], [(_VTK_QUAD, range(4))])
    steel = _cube_at(0, cells={"stress": [7]})
    blocks = _blocks(
        [("steel", steel), ("rubber", _cube_at(1)), ("support", face)], is_collection=is_collection
    )
    mesh = Mesh.from_vtk(blocks)
    # the 4 points between the cubes are the same ones, and so are the face's
    assert len(mesh.points) == 12
    assert _group_sizes(mesh) == {"steel": 1, "rubber": 1, "support": 1}
    steel_cell, rubber_cell = mesh.cells[CellType.HEXAHEDRON].tolist()
    assert mesh.points[steel_cell].tolist() == np.array(_CUBE).tolist()
    assert mesh.points[rubber_cell].tolist() == (np.array(_CUBE) + np.array([1, 0, 0])).tolist()
    assert _rows(mesh, mesh.groups["steel"]) == {tuple(steel_cell)}
    assert _rows(mesh, mesh.groups["rubber"]) == {tuple(rubber_cell)}
    assert _rows(mesh, mesh.groups["support"]) == {tuple(steel_cell[i] for i in (0, 3, 7, 4))}
    # the points of the face, which has no T, have the cube's
    assert mesh.fields["T"].values.tolist() == mesh.points[:, 0].tolist()
    # a field of one block: NaN on the others
    stress = _values(mesh, "stress")
    assert {name: stress[number] for name, (number,) in mesh.groups.items()} == {
        "steel": [7],
        "rubber": None,
        "support": None,
    }
    # the 10 outer faces of the cubes, not the 2 between them
    (surface,) = mesh_surfaces(mesh, [mesh.group_cells(["steel", "rubber"])])
    assert surface.quad_count == 10


def test_vtk_s_blocks_share_the_points_and_the_face_that_more_than_two_have() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    # small cells far from the origin, as in a map's projection: closer than a float32 tells
    corners = np.array(_CUBE) * 0.01 + np.array([6e6, 0, 0])
    # the face between the two cubes, from each side; it has no T, and comes first
    sides = [
        _grid_of_rows(corners[numbers].tolist(), [(_VTK_QUAD, range(4))])
        for numbers in ([1, 2, 6, 5], [5, 6, 2, 1])
    ]
    first, second = (
        _grid_of_rows((corners + np.array([x, 0, 0])).tolist(), [(_VTK_HEXAHEDRON, range(8))])
        for x in (0, 0.01)
    )
    # the same x for the points that the cubes share
    for corner, same in ((0, 1), (3, 2), (4, 5), (7, 6)):
        second.GetPoints().SetPoint(corner, first.GetPoints().GetPoint(same))
    for cube in (first, second):
        cube.GetPointData().AddArray(_vtk_array(np.full(8, 20.0), "T"))
    blocks = [("left", sides[0]), ("right", sides[1]), ("first", first), ("second", second)]
    mesh = Mesh.from_vtk(_blocks(blocks))
    assert len(mesh.points) == 12
    assert mesh.fields["T"].values.tolist() == [20] * 12
    assert len(mesh.cells[CellType.QUAD]) == 1
    assert mesh.groups["left"].tolist() == mesh.groups["right"].tolist()
    assert _group_sizes(mesh) == {"left": 1, "right": 1, "first": 1, "second": 1}


def test_vtk_s_blocks_keep_apart_the_points_where_a_field_has_two_values() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    # a stress of 100 in the steel and 5 in the rubber, but at one of the 4 points between them
    rubber = [100, 5, 5, 5, 5, 5, 5, 5]
    blocks = _blocks(
        [
            ("steel", _cube_at(0, points={"stress": np.array([100] * 8)})),
            ("rubber", _cube_at(1, points={"stress": np.array(rubber)})),
        ]
    )
    mesh = Mesh.from_vtk(blocks)
    steel_cell, rubber_cell = mesh.cells[CellType.HEXAHEDRON]
    stress = mesh.fields["stress"].values
    assert stress[steel_cell].tolist() == [100] * 8
    assert stress[rubber_cell].tolist() == rubber
    assert len(mesh.points) == 15
    # a displacement that jumps along y alone, between two fields that don't
    still = np.zeros((8, 2), dtype=np.float32)
    jump = still + np.array([0, 1], dtype=np.float32)
    moved = [
        _cube_at(x, points={"before": still, "move": move, "after": still})
        for x, move in ((0, still), (1, jump))
    ]
    mesh = Mesh.from_vtk(_blocks([("still", moved[0]), ("moved", moved[1])]))
    assert len(mesh.points) == 16
    assert mesh.fields["move"].values.tolist() == [[0, 0]] * 8 + [[0, 1]] * 8
    assert mesh.fields["move"].values.dtype == np.float32
    # a field that the mesh doesn't keep separates no points
    assert len(Mesh.from_vtk(blocks, fields=["T"]).points) == 12


def test_vtk_s_blocks_that_do_not_touch_keep_their_points_and_values() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    moves = np.arange(24, dtype=np.float32).reshape(8, 3)
    parts = [("near", _cube_at(0, points={"move": moves})), ("far", _cube_at(5))]
    mesh = Mesh.from_vtk(_blocks(parts))
    assert len(mesh.points) == 16
    assert mesh.fields["T"].values.tolist() == mesh.points[:, 0].tolist()
    near_cell, far_cell = mesh.cells[CellType.HEXAHEDRON]
    assert mesh.fields["move"].values[near_cell].tolist() == moves.tolist()
    assert np.isnan(mesh.fields["move"].values[far_cell]).all()
    assert mesh.fields["move"].values.dtype == np.float32  # NaN needs no float64


def test_vtk_s_blocks_keep_apart_two_points_at_one_place() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")

    def with_ids(x: float, ids: Sequence[int]) -> Any:
        grid = _cube_at(x)
        grid.GetPointData().SetGlobalIds(_vtk_array(np.array(ids), "ids"))
        return grid

    # the ids of the first cube's points on x = 1, but one: the other side of a contact
    second = with_ids(1, [1, 8, 9, 2, 10, 11, 12, 6])
    # fields: the ids alone tell the points apart, not their array as a field
    mesh = Mesh.from_vtk(
        _blocks([("first", with_ids(0, range(8))), ("second", second)]), fields=["T"]
    )
    assert len(mesh.points) == 13
    # the ids of two files, each from 0: the place tells the points apart
    files = [("one", with_ids(0, range(8))), ("other", with_ids(5, range(8)))]
    assert len(Mesh.from_vtk(_blocks(files), fields=[]).points) == 16
    # ids in one block only don't say which points are the same: the places do
    mixed = [("ids", with_ids(0, range(8))), ("none", _cube_at(1))]
    assert len(Mesh.from_vtk(_blocks(mixed), fields=["T"]).points) == 12
    # without ids, a place twice in one block, as on a crack, doesn't say which point to share
    rows: list[tuple[int, Sequence[int]]] = [
        (_VTK_HEXAHEDRON, range(8)),
        (_VTK_TRIANGLE, [0, 8, 3]),
    ]
    cracked = _grid_of_rows([*_CUBE, _CUBE[1]], rows)
    mesh = Mesh.from_vtk(_blocks([("cracked", cracked), ("whole", _cube_at(1))]))
    assert len(mesh.points) == 9 + 8 - 3
    assert mesh.cells[CellType.TRIANGLE][0, 1] != mesh.cells[CellType.HEXAHEDRON][0, 1]


def test_a_cell_of_two_vtk_blocks_is_one_cell_of_both_groups() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    corners = np.concatenate([np.array(_CUBE), np.array(_CUBE) + np.array([2, 0, 0])])
    every = _grid_of_rows(
        corners.tolist(), [(_VTK_HEXAHEDRON, range(8)), (_VTK_HEXAHEDRON, range(8, 16))]
    )
    every.GetCellData().AddArray(_vtk_array([[np.nan, 1.0], [2.0, 3.0]], "pair"))
    part = _cube_at(0, cells={"pair": [[8.0, 9.0]]})
    far = _cube_at(5)
    # each order: the first block's values, and the next one's where it has none
    for blocks, values in (
        ([("part", part), ("far", far), ("every", every)], [8, 9]),
        ([("far", far), ("every", every), ("part", part)], [8, 1]),
    ):
        mesh = Mesh.from_vtk(_blocks(blocks))
        assert mesh.cell_count == 3
        assert _group_sizes(mesh) == {"part": 1, "far": 1, "every": 2}
        (shared,) = mesh.groups["part"].tolist()
        assert shared in mesh.groups["every"].tolist()
        assert mesh.fields["pair"].values[shared].tolist() == values
        (surface,) = mesh_surfaces(mesh, [np.arange(3)])
        assert surface.quad_count == 18  # a cell given twice would hide its faces


def test_vtk_s_blocks_give_their_names_and_leave_out_what_has_no_cell_to_draw() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (VTK's)
        vtkMultiPieceDataSet,
        vtkTable,
        vtkUnstructuredGrid,
    )

    # two parts of one block, as a parallel computation writes them
    pieces = vtkMultiPieceDataSet()
    pieces.SetPiece(0, _cube_at(0))
    pieces.SetPiece(2, _cube_at(1))
    nodes = _grid_of_rows([(9, 9, 9)], [(_VTK_VERTEX, [0])])
    solids = _blocks([("part", pieces), ("shell", _cube_at(4)), (None, _cube_at(6)), ("gap", None)])
    sets = _blocks([("shell", _cube_at(8)), ("table", vtkTable()), ("part", nodes)])
    empty = ("empty", vtkUnstructuredGrid())
    # two blocks of the same name side by side: one group
    twins = [("bolt", _cube_at(x)) for x in (20, 22)]
    # the same names two levels deep
    zones = [
        (zone, _blocks([("Sets", _blocks([("inlet", _cube_at(x))]))]))
        for zone, x in (("A", 30), ("B", 32))
    ]
    # a vertex beside a cell to draw
    mixed = _cube_at(40)
    mixed.InsertNextCell(_VTK_VERTEX, 1, [0])
    dataset = _blocks([("Solids", solids), ("Sets", sets), empty, *twins, *zones, ("mixed", mixed)])
    mesh = Mesh.from_vtk(dataset)
    assert _group_sizes(mesh) == {
        "part": 2,
        "Solids/shell": 1,
        "Block 2": 1,
        "Sets/shell": 1,
        "bolt": 2,
        "A/Sets/inlet": 1,
        "B/Sets/inlet": 1,
        "mixed": 1,
    }
    assert len(mesh.points) == 12 + 8 * 8  # not the node alone
    assert not solids.HasMetaData(2)  # the user's dataset is left as it is
    nothing = Mesh.from_vtk(_blocks([("part", nodes)]))
    assert (nothing.points.shape, nothing.cell_count, dict(nothing.groups)) == ((0, 3), 0, {})
    with pytest.raises(TypeError, match="of a vtkTable: give a vtkDataSet"):
        Mesh.from_vtk(vtkTable())


def test_vtk_s_blocks_take_groups_and_fields_of_the_arrays_that_some_have() -> None:
    pytest.importorskip("vtkmodules.vtkCommonDataModel")
    fixed = np.array([1], dtype=np.uint8)
    second = _cube_at(1, cells={"fixed": fixed, "size": [[1.0, 2.0]]})
    blocks = _blocks(
        [("first", _cube_at(0, cells={"level": [3], "size": [1.0]})), ("second", second)]
    )
    mesh = Mesh.from_vtk(blocks, groups=["fixed"])
    assert mesh.groups["fixed"].tolist() == mesh.groups["second"].tolist()
    # not the group's array, nor the one of 1 component, then 2
    assert list(mesh.fields) == ["T", "level"]
    assert _values(mesh, "level") == [[3], None]
    with pytest.raises(ValueError, match="'size': its blocks have 1 and 2 components"):
        Mesh.from_vtk(blocks, fields=["size"])
    with pytest.raises(ValueError, match="'other': the arrays of the cell data are 'level'"):
        Mesh.from_vtk(blocks, groups=["other"])
    longer = _cube_at(1, points={"T": np.arange(9.0)})
    with pytest.raises(ValueError, match="'T' of 9 values: its block needs 8"):
        Mesh.from_vtk(_blocks([("first", _cube_at(0)), ("longer", longer)]))
    with pytest.raises(ValueError, match="two groups named 'fixed'"):
        Mesh.from_vtk(_blocks([("fixed", second)]), groups=["fixed"])


@given(
    st.lists(st.tuples(*[st.integers(0, 6)] * 4), min_size=1, max_size=20),
    st.sets(st.integers(0, 19)),
)
def test_a_surface_has_the_faces_that_one_cell_alone_has(
    cells: list[tuple[int, int, int, int]], numbers: set[int]
) -> None:
    chosen = sorted(number for number in numbers if number < len(cells))
    points = np.arange(21).reshape(7, 3)
    surface = _surface(Mesh(points, {CellType.TETRA: cells}), chosen)
    corners = ((0, 1, 3), (1, 2, 3), (2, 0, 3), (0, 2, 1))
    faces = [tuple(sorted(cells[cell][at] for at in face)) for cell in chosen for face in corners]
    drawn = sorted(tuple(sorted(triangle)) for triangle in surface.triangles.tolist())
    assert drawn == sorted(face for face in faces if faces.count(face) == 1)
    sides = {tuple(sorted(pair)) for a, b, c in drawn for pair in ((a, b), (b, c), (a, c))}
    assert surface.edges.tolist() == [list(side) for side in sorted(sides)]


@pytest.mark.parametrize("mixes", [1, 3])
def test_a_surface_is_exact_when_faces_share_their_mix(
    monkeypatch: pytest.MonkeyPatch, mixes: int
) -> None:
    """The mix of a face's points only sorts the faces: it never tells that two are equal."""
    points, hexahedra = _grid((3, 3, 2))
    mesh = Mesh(points, {CellType.HEXAHEDRON: hexahedra})
    expected = _surface(mesh, range(mesh.cell_count))
    # one mix for all the faces, or for a third of them, the others keeping their own
    shared = np.uint64(1 << 63)  # sorted among the others, not before them
    faces_mix = meshes._face_mix  # noqa: SLF001 (no mesh that a test can hold has such faces)

    def mix(high: NDArray[Any], low: NDArray[Any]) -> NDArray[Any]:
        own = faces_mix(high, low)
        mixed: NDArray[Any] = np.where(own % np.uint64(mixes) == 0, shared, own)
        return mixed

    monkeypatch.setattr(meshes, "_face_mix", mix)
    surface = _surface(mesh, range(mesh.cell_count))
    assert surface.triangles.tolist() == expected.triangles.tolist()
    assert surface.triangle_cells.tolist() == expected.triangle_cells.tolist()


def test_a_group_s_cells_and_those_outside_groups_are_sorted_each_one_once() -> None:
    mesh = Mesh([[0, 0], [1, 0]], {CellType.LINE: [[0, 1]] * 5}, {"a": [3, 0, 3], "b": [1, 0]})
    assert mesh.groups["a"].tolist() == [0, 3]
    assert mesh.group_cells(["a", "b", "gone"]).tolist() == [0, 1, 3]
    assert cells_outside(mesh, ["a", "b", "gone"]).tolist() == [2, 4]


def test_meshes_have_the_same_cells_when_they_differ_by_their_fields_alone() -> None:
    points = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
    cells, groups = {CellType.QUAD: [[0, 1, 2, 3]], CellType.TETRA: [[0, 1, 2, 3]]}, {"all": [0]}
    mesh = Mesh(points, cells, groups)
    fields = {"T": MeshField([1, 2, 3, 4], on=FieldLocation.POINTS)}
    assert has_same_cells(mesh, Mesh(points, cells, groups, fields))
    others = [
        Mesh([*points[:3], [0, 2, 0]], cells, groups),
        Mesh(points, {**cells, CellType.QUAD: [[3, 2, 1, 0]]}, groups),
        # the same arrays in another order of the kinds, which numbers the cells
        Mesh(points, dict(reversed(list(cells.items()))), groups),
        Mesh(points, cells, {"all": [1]}),
        Mesh(points, cells, {"some": [0]}),
        Mesh(points, cells),
    ]
    assert not any(has_same_cells(mesh, other) for other in others)


@pytest.mark.parametrize(
    "texts",
    [
        {"cells": "{number}"},
        {"cell": "{"},
        {"cell": "{0}"},
        {"point": "{point}"},
        {"cell": "{value}"},
        {"value": "{field.x}"},
        {"cell": "{number:s}"},
        {"cell": "{number:c}"},  # a letter, for a small number
        {"cell": "{number:.3}"},  # these three raise once written
        {"cell": "{number:,_}"},
        {"cell": "{number:,n}"},
        {"cell": "{number:<09}"},  # "120000000" for the cell 12
        {"cell": "{number:9>8}"},
        {"cell": "{number!s:.3}"},  # these two would cut what they show
        {"value": "{field}: {value:.3}"},
        {"cell": "{number:{number}}"},
        {"cell": "{number:100}"},
        {"cell": "{number:0100}"},
        {"cell": "{number:.1e}"},
        {"cell": "{number:g}"},
        {"cell": "{number:x}"},  # "10" for the cell 16
        {"cell": T("{0}")},  # the code's own mistake, not a translation's
        {"cell": cast("Any", 5)},
    ],
)
def test_a_mesh_view_refuses_a_text_at_the_mouse_that_it_cannot_write(
    texts: dict[str, str],
) -> None:
    with pytest.raises(ValueError, match="at the mouse"):
        MeshView(hover_texts=texts)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("{number:,}", "1,234"),
        ("{number:_d}", "1_234"),
        ("{number:+}", "+1234"),
        ("{number:06}", "001234"),
        ("{number:>8}", "    1234"),
        ("{number:*^9,}", "**1,234**"),
        ("{number:99}", f"{1234:99}"),
    ],
)
def test_a_text_at_the_mouse_writes_a_number_as_its_format_says(text: str, shown: str) -> None:
    texts = MeshView(hover_texts={"point": text}).hover_texts
    hover_text = MeshHoverText(TEXT_CASES["no-field"].make_mesh(), None, None, "", texts)
    assert hover_text.at(MeshSpot(1, 1, 1234)) == shown


def test_a_text_at_the_mouse_can_write_a_number_as_the_locale_does() -> None:
    texts = MeshView(hover_texts={"point": "{number:n}"}).hover_texts
    hover_text = MeshHoverText(TEXT_CASES["no-field"].make_mesh(), None, None, "", texts)
    # read now: another test of the process can have set the locale, such as "1,234"
    assert hover_text.at(MeshSpot(1, 1, 1234)) == format(1234, "n")


@pytest.mark.parametrize("name", list(TEXT_CASES))
def test_the_text_of_a_place_has_the_exact_value_of_its_cell_or_point(name: str) -> None:
    case = TEXT_CASES[name]
    view = case.pick().view()
    assert view.mesh is not None
    text = MeshHoverText(
        view.mesh, view.shown_field, view.shown_component, view.magnitude_text, view.hover_texts
    )
    assert text.at(MeshSpot(*case.spot)) == case.text
