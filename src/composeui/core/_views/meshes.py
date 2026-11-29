"""The 3D mesh view, the mesh it shows and its camera."""

from __future__ import annotations

import enum
import math
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Optional

import attrs
from typing_extensions import override

from composeui.core._views.base import OMIT, UI_TEXT, View, define_view
from composeui.core.signal import SignalNoArgs

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from numpy.typing import ArrayLike, NDArray


class CellType(enum.Enum):
    """A kind of cell of a mesh, named as VTK and meshio name it."""

    LINE = "line"
    TRIANGLE = "triangle"
    QUAD = "quad"
    TETRA = "tetra"
    PYRAMID = "pyramid"
    WEDGE = "wedge"
    HEXAHEDRON = "hexahedron"

    @property
    def point_count(self) -> int:
        """Get the count of points of a cell of this kind."""
        return _POINT_COUNTS[self]


_POINT_COUNTS = {
    CellType.LINE: 2,
    CellType.TRIANGLE: 3,
    CellType.QUAD: 4,
    CellType.TETRA: 4,
    CellType.PYRAMID: 5,
    CellType.WEDGE: 6,
    CellType.HEXAHEDRON: 8,
}


#: the coordinates of a point in the plane, and in space
_PLANE, _SPACE = 2, 3
#: the dimensions of a table of indices: a row per cell
_TABLE = 2


def _read_only(array: NDArray[Any]) -> NDArray[Any]:
    array.setflags(write=False)
    return array


class Mesh:
    """Points in space, the cells that join them, and named groups of cells.

    `points` is an array of shape (n, 3), or (n, 2) for a mesh in the plane z = 0. `cells` maps
    each `CellType` to an array of shape (m, k): a row per cell, the indices of its k points,
    in the order of VTK and meshio. The cells are numbered across the kinds, in the order of
    `cells`. A group maps its name to the numbers of its cells, e.g. the faces where a load
    applies. The mesh copies the arrays and makes them read-only: assign a new mesh to change it.

    It needs NumPy, which the `mesh` extra installs.
    """

    __slots__ = ("_cells", "_groups", "_points")

    def __init__(
        self,
        points: ArrayLike,
        cells: Mapping[CellType, ArrayLike],
        groups: Optional[Mapping[str, ArrayLike]] = None,
    ) -> None:
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        coordinates = np.array(points, dtype=np.float64)
        if coordinates.ndim != _TABLE or coordinates.shape[1] not in (_PLANE, _SPACE):
            msg = f"Cannot make a mesh of points of shape {coordinates.shape}: give (n, 3)."
            raise ValueError(msg)
        if not np.isfinite(coordinates).all():
            msg = "Cannot make a mesh of points that aren't finite."
            raise ValueError(msg)
        if coordinates.shape[1] == _PLANE:
            coordinates = np.column_stack([coordinates, np.zeros(len(coordinates))])
        self._points = _read_only(coordinates)
        self._cells = MappingProxyType(
            {
                CellType(kind): self._cell_array(CellType(kind), indices)
                for kind, indices in cells.items()
            }
        )
        cell_count = sum(len(indices) for indices in self._cells.values())
        self._groups = MappingProxyType(
            {
                name: self._group_array(name, numbers, cell_count)
                for name, numbers in (groups or {}).items()
            }
        )

    def _cell_array(self, kind: CellType, indices: ArrayLike) -> NDArray[Any]:
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        array = np.array(indices)
        if array.size == 0:
            return _read_only(np.zeros((0, kind.point_count), dtype=np.int64))
        if array.dtype.kind not in "iu":
            msg = f"Cannot make {kind.value} cells of {array.dtype} indices: give integers."
            raise ValueError(msg)
        if array.ndim != _TABLE or array.shape[1] != kind.point_count:
            msg = (
                f"Cannot make {kind.value} cells of shape {array.shape}: give (m,"
                f" {kind.point_count})."
            )
            raise ValueError(msg)
        if array.min() < 0 or array.max() >= len(self._points):
            msg = f"Cannot make {kind.value} cells of points outside 0 to {len(self._points) - 1}."
            raise ValueError(msg)
        return _read_only(array.astype(np.int64))

    @staticmethod
    def _group_array(name: str, numbers: ArrayLike, cell_count: int) -> NDArray[Any]:
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        if not name:
            msg = "Cannot name a mesh's group with an empty name."
            raise ValueError(msg)
        array = np.array(numbers).reshape(-1)
        if array.size == 0:
            return _read_only(np.zeros(0, dtype=np.int64))
        if array.dtype.kind not in "iu":
            msg = f"Cannot make the group {name!r} of {array.dtype} cell numbers: give integers."
            raise ValueError(msg)
        if array.min() < 0 or array.max() >= cell_count:
            msg = f"Cannot make the group {name!r} of cells outside 0 to {cell_count - 1}."
            raise ValueError(msg)
        return _read_only(np.unique(array.astype(np.int64)))

    def __copy__(self) -> Mesh:
        return self  # read-only: a copy would be the same

    def __deepcopy__(self, _memo: dict[int, object]) -> Mesh:
        return self  # as `child` copies its views' defaults

    @override
    def __reduce__(self) -> tuple[type[Mesh], tuple[object, ...]]:
        # its arrays, as a session saved by `session_idle` pickles its views
        return (Mesh, (self._points, dict(self._cells), dict(self._groups)))

    @property
    def points(self) -> NDArray[Any]:
        """Get the points, an array of shape (n, 3)."""
        return self._points

    @property
    def cells(self) -> Mapping[CellType, NDArray[Any]]:
        """Get the cells of each kind, an array of shape (m, k) per kind."""
        return self._cells

    @property
    def groups(self) -> Mapping[str, NDArray[Any]]:
        """Get the groups: the sorted numbers of each one's cells."""
        return self._groups

    @property
    def cell_count(self) -> int:
        """Get the count of cells of every kind."""
        return sum(len(indices) for indices in self._cells.values())

    def bounds(self) -> Optional[tuple[float, float, float, float, float, float]]:
        """Get x_min, x_max, y_min, y_max, z_min, z_max of the points; None without points."""
        if len(self._points) == 0:
            return None
        low, high = self._points.min(axis=0), self._points.max(axis=0)
        return (
            float(low[0]),
            float(high[0]),
            float(low[1]),
            float(high[1]),
            float(low[2]),
            float(high[2]),
        )

    def group_cells(self, names: Iterable[str]) -> NDArray[Any]:
        """Get the sorted numbers of the cells in any of the groups `names` that the mesh has."""
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        arrays = [self._groups[name] for name in names if name in self._groups]
        return np.unique(np.concatenate(arrays)) if arrays else np.zeros(0, dtype=np.int64)


def _check_vector(
    _instance: Any, attribute: attrs.Attribute[Any], value: tuple[float, float, float]
) -> None:
    if not all(math.isfinite(component) for component in value):
        msg = f"Cannot set a camera's {attribute.name} to {value}: give finite numbers."
        raise ValueError(msg)


def _vector(value: Iterable[float]) -> tuple[float, float, float]:
    x, y, z = (float(component) for component in value)
    return x, y, z


@attrs.frozen(kw_only=True)
class MeshCamera:
    """Where a 3D view looks from, what it looks at, and which way is up on screen."""

    position: tuple[float, float, float] = attrs.field(converter=_vector, validator=_check_vector)
    focal_point: tuple[float, float, float] = attrs.field(
        converter=_vector, validator=_check_vector
    )
    #: the direction that points up on screen
    view_up: tuple[float, float, float] = attrs.field(
        default=(0.0, 0.0, 1.0), converter=_vector, validator=_check_vector
    )

    def __attrs_post_init__(self) -> None:
        if self.position == self.focal_point:
            msg = "Cannot place a camera on its focal point: it would look nowhere."
            raise ValueError(msg)
        if self.view_up == (0.0, 0.0, 0.0):
            msg = "Cannot set a camera's view_up to (0, 0, 0): give a direction."
            raise ValueError(msg)
        sight = [f - p for f, p in zip(self.focal_point, self.position)]
        up = self.view_up
        cross = (
            sight[1] * up[2] - sight[2] * up[1],
            sight[2] * up[0] - sight[0] * up[2],
            sight[0] * up[1] - sight[1] * up[0],
        )
        # parallel: no direction is up on screen, and VTK draws nothing
        if math.hypot(*cross) <= _PARALLEL * math.hypot(*sight) * math.hypot(*up):
            msg = (
                f"Cannot set a camera's view_up to {up}, along the line it looks on: give a"
                " direction across it."
            )
            raise ValueError(msg)


#: the sine of the angle between two directions below which they are parallel
_PARALLEL = 1e-6


class OtherCells(enum.Enum):
    """How a mesh view draws the cells in none of its shown groups."""

    #: left out: the groups alone
    HIDDEN = "hidden"
    #: in grey that the groups show through, inside the part too
    TRANSPARENT = "transparent"
    #: in grey, opaque: the groups on the part's surface
    SHOWN = "shown"


#: the angle that a 3D view's camera sees, top to bottom, in degrees: VTK's own
MESH_VIEW_ANGLE = 30.0


@define_view
class MeshView(View):
    """An interactive 3D view of a mesh, its groups shown in their own colors.

    Qt uses VTK, which the `mesh` extra installs: the user rotates the mesh with the left
    button, pans with the middle one, and zooms with the wheel. Textual and the web don't
    render this view. Qt shows the `description` instead, without VTK or on a platform without
    OpenGL windows, such as Qt's ``offscreen`` one for tests. With ``camera=None``, the view
    fits the mesh. A user's move sets `camera`. A study saves `camera`, `shown_groups` and
    `other_cells`, but not the mesh.
    """

    _renderer_key = "mesh"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    mesh: Optional[Mesh] = attrs.field(default=None, metadata={OMIT: True})
    #: what the mesh shows, for a screen reader and where the view cannot show
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the groups shown, each in its color, the other cells as `other_cells` says; empty: the
    #: whole mesh, in one color. A name that the mesh doesn't have shows nothing
    shown_groups: list[str] = attrs.field(factory=list[str])
    #: how the cells in none of the shown groups are drawn, while groups are shown
    other_cells: OtherCells = attrs.field(default=OtherCells.TRANSPARENT)
    #: True draws the cells' edges
    edges: bool = attrs.field(default=True, metadata={OMIT: True})
    #: None fits the mesh; otherwise the camera to keep
    camera: Optional[MeshCamera] = attrs.field(default=None)
    height: int = attrs.field(default=400, validator=attrs.validators.ge(1), metadata={OMIT: True})
    #: the user moved the camera; `camera` already holds the new one
    camera_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @staticmethod
    def fitted_camera(mesh: Optional[Mesh]) -> MeshCamera:
        """Get a camera that shows the whole mesh: from the side of +z for a flat mesh."""
        bounds = mesh.bounds() if mesh is not None else None
        x_min, x_max, y_min, y_max, z_min, z_max = bounds or (-1, 1, -1, 1, -1, 1)
        center = ((x_min + x_max) / 2, (y_min + y_max) / 2, (z_min + z_max) / 2)
        radius = math.hypot(x_max - x_min, y_max - y_min, z_max - z_min) / 2 or 1.0
        distance = radius / math.sin(math.radians(MESH_VIEW_ANGLE / 2))
        if z_min == z_max:
            direction, view_up = (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)
        else:
            side = 1 / math.sqrt(3)
            direction, view_up = (side, -side, side), (0.0, 0.0, 1.0)
        return MeshCamera(
            position=tuple(c + d * distance for c, d in zip(center, direction)),
            focal_point=center,
            view_up=view_up,
        )
