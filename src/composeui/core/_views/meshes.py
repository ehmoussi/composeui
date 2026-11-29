"""The 3D mesh view, the mesh it shows and its camera."""

from __future__ import annotations

import enum
import hashlib
import math
import re
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, NamedTuple, Optional, Protocol, Union

import attrs
from typing_extensions import TypeIs, override

from composeui.core._views.base import OMIT, UI_TEXT, View, define_view
from composeui.core.signal import SignalNoArgs

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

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
    `from_meshlane`, `from_medcoupling`, `from_mefikit` and `from_pyvista` make a mesh of the mesh
    of another library.

    It needs NumPy, which the `mesh` extra installs.
    """

    __slots__ = ("_cells", "_digest", "_groups", "_points")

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
        self._digest: Optional[str] = None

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
    def digest(self) -> str:
        """Get the SHA-256 of the points, cells and groups, in hexadecimal: a digest per mesh."""
        if self._digest is None:
            import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

            digest = hashlib.sha256()
            # each part after its length: two meshes can't give the same bytes
            parts = [self._points.data]
            for kind, indices in self._cells.items():
                parts += [memoryview(kind.value.encode()), indices.data]
            for name, numbers in self._groups.items():
                parts += [memoryview(name.encode()), numbers.data]
            for part in parts:
                digest.update(np.int64(part.nbytes).tobytes())
                digest.update(part)
            self._digest = digest.hexdigest()  # once: a mesh doesn't change
        return self._digest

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

    @classmethod
    def from_meshlane(cls, mesh: MeshioMeshLike) -> Mesh:
        """Make a mesh of a meshlane `Mesh`, or of a meshio one, its cell sets as groups.

        A cell of higher order keeps its corners, and a vertex cell is left out. A polygon, a
        polyhedron or another kind of cell raises a `ValueError`. The point sets are left out.
        """
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        parts: list[_Part] = []
        #: the first number, the count and the name of each block's cells
        blocks: list[tuple[int, int, str]] = []
        first = 0
        for index, block in enumerate(mesh.cells):
            blocks.append((first, len(block.data), f"block {index} ({block.type})"))
            kind = _meshio_kind(block.type)
            if kind is not None and len(block.data) > 0:  # an empty block: of shape (0,)
                corners = np.asarray(block.data)[:, : kind.point_count]
                parts.append((kind, corners, np.arange(first, first + len(corners))))
            first += len(block.data)
        groups = {
            name: [
                _in_block(name, numbers, *block)
                for numbers, block in zip(numbers_per_block, blocks)
                if numbers is not None
            ]
            for name, numbers_per_block in mesh.cell_sets.items()
        }
        return _gathered(mesh.points, parts, first, groups)

    @classmethod
    def from_medcoupling(
        cls, mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike, MedFileMeshLike]
    ) -> Mesh:
        """Make a mesh of a MEDCoupling mesh, such as a `MEDCouplingUMesh` or a `MEDFileUMesh`.

        A `MEDFileUMesh`, such as ``MEDFileUMesh.New(path)`` reads, gives the cells of each of its
        levels, the faces of a volume mesh too, and its groups of cells. A structured mesh, such
        as a `MEDCouplingCMesh` or a `MEDFileCMesh`, becomes unstructured first. A cell of higher
        order keeps its corners, and a vertex cell is left out. A polygon, a polyhedron or
        another kind of cell raises a `ValueError`. The groups of points are left out.
        """
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        levels = (
            [
                (
                    f"level {level}",
                    _unstructured(mesh.getMeshAtLevel(level)),
                    {
                        name: mesh.getGroupArr(level, name, _IN_LEVEL).toNumPyArray()
                        for name in mesh.getGroupsOnSpecifiedLev(level)
                    },
                )
                for level in mesh.getNonEmptyLevels()
            ]
            if _is_med_file_mesh(mesh)
            else [("the mesh", _unstructured(mesh), {})]
        )
        parts: list[_Part] = []
        groups: dict[str, list[NDArray[Any]]] = {}
        first = 0
        for where, level_mesh, level_groups in levels:
            count = _medcoupling_parts(level_mesh, first, parts)
            for name, numbers in level_groups.items():
                groups.setdefault(name, []).append(_in_block(name, numbers, first, count, where))
            first += count
        # the levels share their points; a file of points only has nothing to draw
        points = _med_points(levels[0][1].getCoords()) if levels else np.zeros((0, _SPACE))
        return _gathered(points, parts, first, groups)

    @classmethod
    def from_mefikit(cls, umesh: MefikitUMeshLike) -> Mesh:
        """Make a mesh of a mefikit `UMesh`, with its groups.

        A cell of higher order keeps its corners, and a vertex cell is left out. A polygon, a
        polyhedron or another kind of cell raises a `ValueError`.
        """
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        parts: list[_Part] = []
        #: the first number, the count and the name of each block's cells
        blocks: dict[str, tuple[int, int, str]] = {}
        first = 0
        for name, block in umesh.blocks().items():
            blocks[name] = (first, len(block), f"block {name}")
            kind = _mefikit_kind(name)
            if kind is not None:
                corners = np.asarray(block)[:, : kind.point_count]
                parts.append((kind, corners, np.arange(first, first + len(corners))))
            first += len(block)
        groups = {
            name: [
                _in_block(name, numbers, *blocks[block_name])
                for block_name, numbers in group.ids().items()
            ]
            for name, group in umesh.groups.items()
        }
        return _gathered(umesh.coords(), parts, first, groups)

    @classmethod
    def from_pyvista(
        cls, grid: Union[PyvistaGridLike, PyvistaDataSetLike], groups: Iterable[str] = ()
    ) -> Mesh:
        """Make a mesh of a PyVista dataset, such as an `UnstructuredGrid`.

        Another dataset, such as a `PolyData` or an `ImageData`, becomes an `UnstructuredGrid`
        first. Each name of `groups` names a boolean array of the grid's `cell_data`: the group
        of the cells where it is true. A cell of higher order keeps its corners, and a vertex
        cell is left out. A polygon, a polyhedron or another kind of cell raises a
        `ValueError`: split them into triangles and tetrahedra first, with ``grid.triangulate()``.
        A wedge whose first triangle turns away from its other triangle, as VTK 9.6 turns them,
        is turned over.
        """
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        if isinstance(groups, str):
            msg = f"Cannot take groups={groups!r}, a name: give a list of names, [{groups!r}]."
            raise TypeError(msg)
        unstructured = grid if _is_unstructured_grid(grid) else grid.cast_to_unstructured_grid()
        points = np.asarray(unstructured.points)
        types = np.asarray(unstructured.celltypes)
        connectivity = np.asarray(unstructured.cell_connectivity)
        # cell_offsets: PyVista 0.48 and later, which deprecates offset
        offsets = getattr(unstructured, "cell_offsets", None)
        starts = np.asarray(unstructured.offset if offsets is None else offsets)[:-1]
        parts: list[_Part] = []
        for code in np.unique(types).tolist():
            if code not in _VTK_KINDS:
                cells = f"VTK's {_VTK_NAMES.get(code, f'type {code}')}"
                raise _unknown_cells(cells, "Split them first, with grid.triangulate().")
            kind, corners = _VTK_KINDS[code]
            if kind is not None:
                numbers = np.flatnonzero(types == code)
                # the cells of a type may differ in size, as Lagrange cells of two orders
                indices = connectivity[starts[numbers, None] + np.array(corners)]
                if kind is CellType.WEDGE:
                    indices = _outward_wedges(points, indices)
                parts.append((kind, indices, numbers))
        mesh_groups: dict[str, list[NDArray[Any]]] = {}
        for name in groups:
            chosen = np.asarray(unstructured.cell_data[name])
            if chosen.dtype != np.bool_:
                msg = f"Cannot make the group {name!r} of {chosen.dtype} cell data: give booleans."
                raise ValueError(msg)
            mesh_groups[name] = [np.flatnonzero(chosen)]
        return _gathered(points, parts, len(types), mesh_groups)


class MeshioCellBlockLike(Protocol):
    """A block of cells of one kind of a meshio or meshlane mesh."""

    @property
    def type(self) -> str: ...
    @property
    def data(self) -> Sequence[Any]: ...


class MeshioMeshLike(Protocol):
    """A meshio or meshlane mesh: points, blocks of cells, and named sets of cells."""

    @property
    def points(self) -> ArrayLike: ...
    @property
    def cells(self) -> Sequence[MeshioCellBlockLike]: ...
    @property
    def cell_sets(self) -> Mapping[str, Sequence[Optional[ArrayLike]]]: ...


class MedCouplingArrayLike(Protocol):
    """A MEDCoupling array: a `DataArrayDouble` or a `DataArrayInt`."""

    def toNumPyArray(self, /) -> NDArray[Any]: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingUMeshLike(Protocol):
    """A MEDCoupling `MEDCouplingUMesh`: points, and the cells of one dimension."""

    def getCoords(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def getNodalConnectivity(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def getNodalConnectivityIndex(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingStructuredLike(Protocol):
    """A structured MEDCoupling mesh, such as a `MEDCouplingCMesh`: its cells unstructured."""

    def buildUnstructured(self, /) -> MedCouplingUMeshLike: ...  # noqa: N802 (MEDCoupling's name)


class MedFileMeshLike(Protocol):
    """A MEDCoupling `MEDFileUMesh` or `MEDFileCMesh`: the cells of each level, and their groups."""

    def getNonEmptyLevels(self, /) -> Sequence[int]: ...  # noqa: N802 (MEDCoupling's name)
    def getMeshAtLevel(  # noqa: N802 (MEDCoupling's name)
        self, level: int, /
    ) -> Union[MedCouplingUMeshLike, MedCouplingStructuredLike]: ...
    def getGroupsOnSpecifiedLev(self, level: int, /) -> Sequence[str]: ...  # noqa: N802 (MEDCoupling's name)
    def getGroupArr(  # noqa: N802 (MEDCoupling's name)
        self, level: int, name: str, renumber: bool, /
    ) -> MedCouplingArrayLike: ...


class MefikitGroupLike(Protocol):
    """A group of a mefikit mesh: the numbers of its cells in each block."""

    def ids(self, /) -> Mapping[str, ArrayLike]: ...


class MefikitUMeshLike(Protocol):
    """A mefikit `UMesh`: points, a block of cells per kind, and named groups of cells."""

    def coords(self, /) -> ArrayLike: ...
    def blocks(self, /) -> Mapping[str, Any]: ...
    @property
    def groups(self) -> Mapping[str, MefikitGroupLike]: ...


class PyvistaGridLike(Protocol):
    """A PyVista `UnstructuredGrid`: points, cells of VTK's types, and data on the cells."""

    @property
    def points(self) -> ArrayLike: ...
    @property
    def celltypes(self) -> ArrayLike: ...
    @property
    def cell_connectivity(self) -> ArrayLike: ...
    @property
    def offset(self) -> ArrayLike: ...
    @property
    def cell_data(self) -> Mapping[str, ArrayLike]: ...


class PyvistaDataSetLike(Protocol):
    """Another PyVista dataset, such as a `PolyData` or an `ImageData`."""

    def cast_to_unstructured_grid(self, /) -> PyvistaGridLike: ...


#: cells of one kind from another library: their corners in VTK's order, and their numbers there
_Part = tuple[CellType, "NDArray[Any]", "NDArray[Any]"]
#: meshio's names of cells whose first points are the corners, as in VTK: "triangle6" and such
_MESHIO_KIND: Final = re.compile(r"(line|triangle|quad|tetra|pyramid|wedge|hexahedron)[0-9]*")


def _meshio_kind(name: str) -> Optional[CellType]:
    """Get the kind of meshio's cells `name`, None for a vertex, which has nothing to draw."""
    if (match := _MESHIO_KIND.fullmatch(name)) is not None:
        return CellType(match[1])
    if name == "vertex":
        return None
    cells = f"meshio's {name}"
    raise _unknown_cells(cells)


#: the kind of each type of MEDCoupling's cells (its `NORM_*`), None for a vertex
_MEDCOUPLING_KINDS: Final = {
    0: None,  # POINT1
    1: CellType.LINE,  # SEG2
    2: CellType.LINE,  # SEG3
    10: CellType.LINE,  # SEG4
    3: CellType.TRIANGLE,  # TRI3
    6: CellType.TRIANGLE,  # TRI6
    7: CellType.TRIANGLE,  # TRI7
    4: CellType.QUAD,  # QUAD4
    8: CellType.QUAD,  # QUAD8
    9: CellType.QUAD,  # QUAD9
    14: CellType.TETRA,  # TETRA4
    20: CellType.TETRA,  # TETRA10
    15: CellType.PYRAMID,  # PYRA5
    23: CellType.PYRAMID,  # PYRA13
    16: CellType.WEDGE,  # PENTA6
    25: CellType.WEDGE,  # PENTA15
    28: CellType.WEDGE,  # PENTA18
    18: CellType.HEXAHEDRON,  # HEXA8
    30: CellType.HEXAHEDRON,  # HEXA20
    27: CellType.HEXAHEDRON,  # HEXA27
}
#: the names of MEDCoupling's types of cells that a mesh cannot hold, for the error
_MEDCOUPLING_NAMES: Final = {5: "NORM_POLYGON", 32: "NORM_QPOLYG", 31: "NORM_POLYHED"}
#: `renum` of `MEDFileUMesh.getGroupArr`: the numbers of a group's cells in their level
_IN_LEVEL: Final = False
#: the corners of a 3D cell of MED in VTK's order: MED turns them the other way; self-inverse
_MED_CORNERS: Final = {
    CellType.TETRA: (0, 1, 3, 2),
    CellType.PYRAMID: (0, 3, 2, 1, 4),
    CellType.WEDGE: (3, 4, 5, 0, 1, 2),
    CellType.HEXAHEDRON: (4, 5, 6, 7, 0, 1, 2, 3),
}


#: the kind of each kind of mefikit's cells, None for a vertex
_MEFIKIT_KINDS: Final = {
    "VERTEX": None,
    "SEG2": CellType.LINE,
    "SEG3": CellType.LINE,
    "SEG4": CellType.LINE,
    "TRI3": CellType.TRIANGLE,
    "TRI6": CellType.TRIANGLE,
    "TRI7": CellType.TRIANGLE,
    "QUAD4": CellType.QUAD,
    "QUAD8": CellType.QUAD,
    "QUAD9": CellType.QUAD,
    "TET4": CellType.TETRA,
    "TET10": CellType.TETRA,
    "WEDGE6": CellType.WEDGE,
    "WEDGE15": CellType.WEDGE,
    "HEX8": CellType.HEXAHEDRON,
    "HEX21": CellType.HEXAHEDRON,
}


def _mefikit_kind(name: str) -> Optional[CellType]:
    if name not in _MEFIKIT_KINDS:
        cells = f"mefikit's {name}"
        raise _unknown_cells(cells)
    return _MEFIKIT_KINDS[name]


#: the kind of each VTK type of cells, None for a vertex, and the corners in a mesh's order
_VTK_KINDS: Final = {
    1: (None, ()),  # VERTEX
    2: (None, ()),  # POLY_VERTEX
    3: (CellType.LINE, (0, 1)),
    21: (CellType.LINE, (0, 1)),  # QUADRATIC_EDGE
    5: (CellType.TRIANGLE, (0, 1, 2)),
    22: (CellType.TRIANGLE, (0, 1, 2)),  # QUADRATIC_TRIANGLE
    9: (CellType.QUAD, (0, 1, 2, 3)),
    23: (CellType.QUAD, (0, 1, 2, 3)),  # QUADRATIC_QUAD
    28: (CellType.QUAD, (0, 1, 2, 3)),  # BIQUADRATIC_QUAD
    8: (CellType.QUAD, (0, 1, 3, 2)),  # PIXEL: its points along x, then y
    10: (CellType.TETRA, (0, 1, 2, 3)),
    24: (CellType.TETRA, (0, 1, 2, 3)),  # QUADRATIC_TETRA
    14: (CellType.PYRAMID, (0, 1, 2, 3, 4)),
    27: (CellType.PYRAMID, (0, 1, 2, 3, 4)),  # QUADRATIC_PYRAMID
    13: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),
    26: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),  # QUADRATIC_WEDGE
    12: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),
    25: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),  # QUADRATIC_HEXAHEDRON
    29: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),  # TRIQUADRATIC_HEXAHEDRON
    11: (CellType.HEXAHEDRON, (0, 1, 3, 2, 4, 5, 7, 6)),  # VOXEL: along x, then y, then z
    35: (CellType.LINE, (0, 1)),  # CUBIC_LINE
    34: (CellType.TRIANGLE, (0, 1, 2)),  # BIQUADRATIC_TRIANGLE
    30: (CellType.QUAD, (0, 1, 2, 3)),  # QUADRATIC_LINEAR_QUAD
    37: (CellType.PYRAMID, (0, 1, 2, 3, 4)),  # TRIQUADRATIC_PYRAMID
    31: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),  # QUADRATIC_LINEAR_WEDGE
    32: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),  # BIQUADRATIC_QUADRATIC_WEDGE
    33: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),  # BIQUADRATIC_QUADRATIC_HEXAHEDRON
    # Lagrange and Bezier cells, of any order: their corners first
    68: (CellType.LINE, (0, 1)),
    75: (CellType.LINE, (0, 1)),
    69: (CellType.TRIANGLE, (0, 1, 2)),
    76: (CellType.TRIANGLE, (0, 1, 2)),
    70: (CellType.QUAD, (0, 1, 2, 3)),
    77: (CellType.QUAD, (0, 1, 2, 3)),
    71: (CellType.TETRA, (0, 1, 2, 3)),
    78: (CellType.TETRA, (0, 1, 2, 3)),
    74: (CellType.PYRAMID, (0, 1, 2, 3, 4)),
    81: (CellType.PYRAMID, (0, 1, 2, 3, 4)),
    73: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),
    80: (CellType.WEDGE, (0, 1, 2, 3, 4, 5)),
    72: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),
    79: (CellType.HEXAHEDRON, (0, 1, 2, 3, 4, 5, 6, 7)),
}
#: the names of VTK's types of cells that a mesh cannot hold, for the error
_VTK_NAMES: Final = {4: "poly-line", 6: "triangle strip", 7: "polygon", 42: "polyhedron"}


def _is_unstructured_grid(
    grid: Union[PyvistaGridLike, PyvistaDataSetLike],
) -> TypeIs[PyvistaGridLike]:
    return hasattr(grid, "celltypes")


#: a wedge's corners with each triangle turned the other way: the wedge turned over
_TURNED_WEDGE: Final = (0, 2, 1, 3, 5, 4)


def _outward_wedges(points: NDArray[Any], wedges: NDArray[Any]) -> NDArray[Any]:
    """Get the wedges with each one's first triangle turned toward its other, as in VTK 9.7.

    VTK 9.6 turns a wedge the other way: a grid's wedges may follow either.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    corners = points[wedges].astype(np.float64)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    rises = corners[:, 3:].mean(axis=1) - corners[:, :3].mean(axis=1)
    away = np.einsum("ij,ij->i", normals, rises) < 0
    return np.where(away[:, None], wedges[:, _TURNED_WEDGE], wedges)


def _is_med_file_mesh(
    mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike, MedFileMeshLike],
) -> TypeIs[MedFileMeshLike]:
    return hasattr(mesh, "getNonEmptyLevels")


def _is_unstructured(
    mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike],
) -> TypeIs[MedCouplingUMeshLike]:
    return hasattr(mesh, "getNodalConnectivity")


def _unstructured(
    mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike],
) -> MedCouplingUMeshLike:
    return mesh if _is_unstructured(mesh) else mesh.buildUnstructured()


def _med_points(coords: MedCouplingArrayLike) -> NDArray[Any]:
    """Get the points of MEDCoupling's coordinates, of 1, 2 or 3 components, in 3 columns."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    points = np.asarray(coords.toNumPyArray(), dtype=np.float64)
    # one component: a flat array, the points of a line
    points = points if points.ndim == _TABLE else points.reshape(-1, 1)
    return np.pad(points, ((0, 0), (0, max(0, _SPACE - points.shape[1]))))


def _medcoupling_parts(mesh: MedCouplingUMeshLike, first: int, parts: list[_Part]) -> int:
    """Add the cells of `mesh`, numbered from `first`, to `parts`, and get their count.

    Each cell is its type followed by its points in the connectivity, from its index there.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    connectivity = mesh.getNodalConnectivity().toNumPyArray()
    starts = mesh.getNodalConnectivityIndex().toNumPyArray()[:-1]
    types = connectivity[starts]
    for code in np.unique(types).tolist():
        if code not in _MEDCOUPLING_KINDS:
            cells = f"MEDCoupling's {_MEDCOUPLING_NAMES.get(code, f'type {code}')}"
            raise _unknown_cells(cells)
        kind = _MEDCOUPLING_KINDS[code]
        if kind is not None:
            numbers = np.flatnonzero(types == code)
            corners = _MED_CORNERS.get(kind, tuple(range(kind.point_count)))
            indices = connectivity[starts[numbers, None] + 1 + np.array(corners)]
            parts.append((kind, indices, numbers + first))
    return len(starts)


def _unknown_cells(name: str, advice: str = "") -> ValueError:
    return ValueError(
        f"Cannot make a mesh of {name} cells: give lines, triangles, quads, tetrahedra,"
        f" pyramids, wedges or hexahedra, of any order. {advice}".rstrip()
    )


def _in_block(group: str, numbers: ArrayLike, first: int, count: int, block: str) -> NDArray[Any]:
    """Get the numbers of the cells of `group` in a block of `count` cells, numbered from `first`.

    A number outside the block would name a cell of another block.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    array = np.asarray(numbers, dtype=np.int64).reshape(-1)
    if array.size > 0 and (array.min() < 0 or array.max() >= count):
        msg = f"Cannot make the group {group!r} of cells outside the {count} cells of {block}."
        raise ValueError(msg)
    return array + first


def _gathered(
    points: ArrayLike,
    parts: Iterable[_Part],
    source_count: int,
    groups: Mapping[str, Iterable[NDArray[Any]]],
) -> Mesh:
    """Make a mesh of the cells of another library, and of its groups of cells.

    The parts of one kind join, in their order, and a group's numbers, those of the other
    library and inside it, follow its cells. A cell that no part has, such as a vertex, leaves
    its groups.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    kinds: dict[CellType, list[tuple[NDArray[Any], NDArray[Any]]]] = {}
    for kind, corners, numbers in parts:
        kinds.setdefault(kind, []).append((corners, numbers))
    renumbered = np.full(source_count, -1, dtype=np.int64)
    cells: dict[CellType, NDArray[Any]] = {}
    first = 0
    for kind, kind_parts in kinds.items():
        cells[kind] = np.concatenate([corners for corners, _numbers in kind_parts])
        numbers = np.concatenate([numbers for _corners, numbers in kind_parts])
        renumbered[numbers] = np.arange(first, first + len(numbers))
        first += len(numbers)
    mesh_groups: dict[str, NDArray[Any]] = {}
    for name, arrays in groups.items():
        numbers = renumbered[np.concatenate([np.zeros(0, dtype=np.int64), *arrays])]
        mesh_groups[name] = numbers[numbers >= 0]
    return Mesh(points, cells, mesh_groups)


#: the faces of each kind of 3D cell, in VTK 9.7's point order: each one's normal points out
_FACES: Final = {
    CellType.TETRA: ((0, 1, 3), (1, 2, 3), (2, 0, 3), (0, 2, 1)),
    CellType.PYRAMID: ((0, 3, 2, 1), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)),
    CellType.WEDGE: ((0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)),
    CellType.HEXAHEDRON: (
        (0, 4, 7, 3),
        (1, 2, 6, 5),
        (0, 1, 5, 4),
        (3, 7, 6, 2),
        (0, 3, 2, 1),
        (4, 5, 6, 7),
    ),
}
#: the bits of a point's index in a key that packs two of them
_INDEX_BITS = 32


class MeshSurface(NamedTuple):
    """The surface of some of a mesh's cells, as a backend draws it: indices of its points.

    A face shared by two of the cells is inside them, and left out.
    """

    #: the points of each triangle, an array of shape (t, 3)
    triangles: NDArray[Any]
    #: the number of the cell that each triangle comes from, an array of shape (t,)
    triangle_cells: NDArray[Any]
    #: the faces' edges, without the diagonals that split a quad, an array of shape (e, 2)
    edges: NDArray[Any]
    #: the line cells, an array of shape (s, 2)
    segments: NDArray[Any]


def mesh_surface(mesh: Mesh, numbers: ArrayLike) -> MeshSurface:
    """Get the surface of the cells `numbers` of `mesh`.

    A 3D cell gives its faces that no other of these cells shares, a 2D cell itself, and a line
    cell a segment.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    chosen = np.asarray(numbers, dtype=np.int64).reshape(-1)
    faces: list[tuple[NDArray[Any], NDArray[Any]]] = []
    solid_faces: dict[int, list[tuple[NDArray[Any], NDArray[Any]]]] = {}
    segments: list[NDArray[Any]] = [np.zeros((0, 2), dtype=np.uint32)]
    first = 0
    for kind, indices in mesh.cells.items():
        cell_numbers = chosen[(chosen >= first) & (chosen < first + len(indices))]
        # half the memory of int64: a mesh of 2**32 points would take 100 GB
        cells = indices[cell_numbers - first].astype(np.uint32)
        first += len(indices)
        if kind is CellType.LINE:
            segments.append(cells)
        elif kind in (CellType.TRIANGLE, CellType.QUAD):
            faces.append((cells, cell_numbers))
        else:
            for face in _FACES[kind]:
                solid_faces.setdefault(len(face), []).append((cells[:, face], cell_numbers))
    faces += [_outer_faces(parts) for parts in solid_faces.values()]
    triangles: list[NDArray[Any]] = [np.zeros((0, 3), dtype=np.uint32)]
    triangle_cells: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    edges: list[NDArray[Any]] = [np.zeros(0, dtype=np.uint64)]
    for points, cell_numbers in faces:
        size = points.shape[1]
        # a quad as two triangles that share its diagonal 0-2
        for corners in ((0, 1, 2), (0, 2, 3))[: size - 2]:
            triangles.append(points[:, corners])
            triangle_cells.append(cell_numbers)
        edges.extend(
            _pair_keys(points[:, corner], points[:, (corner + 1) % size]) for corner in range(size)
        )
    keys = np.unique(np.concatenate(edges))
    return MeshSurface(
        triangles=np.concatenate(triangles).astype(np.int64),
        triangle_cells=np.concatenate(triangle_cells),
        edges=np.column_stack([keys >> _INDEX_BITS, keys & (2**_INDEX_BITS - 1)]).astype(np.int64),
        segments=np.concatenate(segments).astype(np.int64),
    )


def _pair_keys(first: NDArray[Any], second: NDArray[Any]) -> NDArray[Any]:
    """Get a key per pair of points, the same in either order."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    low, high = np.minimum(first, second), np.maximum(first, second)
    keys: NDArray[Any] = (low.astype(np.uint64) << _INDEX_BITS) | high.astype(np.uint64)
    return keys


def _outer_faces(
    parts: list[tuple[NDArray[Any], NDArray[Any]]],
) -> tuple[NDArray[Any], NDArray[Any]]:
    """Get the faces of one size that one cell only has, and their cells' numbers."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    points = np.concatenate([face for face, _numbers in parts])
    cell_numbers = np.concatenate([numbers for _face, numbers in parts])
    corners = np.sort(points, axis=1)
    # two keys per face, the same for the faces of two cells, whatever the order of their
    # points: sorting them puts such faces side by side, faster than np.unique on the rows
    high = _pair_keys(corners[:, 0], corners[:, 1])
    low = (
        _pair_keys(corners[:, 2], corners[:, 3]) if points.shape[1] > _PLANE + 1 else corners[:, 2]
    )
    del corners  # the largest array: room for the sort
    order = np.lexsort((low, high))
    high, low = high[order], low[order]
    same = (high[1:] == high[:-1]) & (low[1:] == low[:-1])
    alone = np.ones(len(order), dtype=bool)
    alone[1:] &= ~same
    alone[:-1] &= ~same
    kept = np.sort(order[alone])
    return points[kept], cell_numbers[kept]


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
#: how each backend draws a mesh view: the width of a line cell on screen, in pixels; the color of
#: the cells' edges; the grey of the cells in none of the shown groups, on a light and on a dark
#: background, and their opacity when transparent, which the groups show through
MESH_LINE_WIDTH: Final = 2.0
MESH_EDGE_COLOR: Final = "#404040"
MESH_OTHER_GREY: Final = {False: "#a0a0a0", True: "#707070"}
MESH_OTHER_OPACITY: Final = 0.2


@define_view
class MeshView(View):
    """An interactive 3D view of a mesh, its groups shown in their own colors.

    Qt draws it with VTK, which the `vtk` extra installs, and the web with vtk.js: the user
    rotates the mesh with the left button, pans with the middle one, and zooms with the wheel.
    Textual doesn't render this view. Qt shows the `description` instead, without VTK or on a
    platform without OpenGL windows, such as Qt's ``offscreen`` one for tests, and the web in a
    browser without WebGL. With ``camera=None``, the view fits the mesh. A user's move sets
    `camera`. A study saves `camera`, `shown_groups` and `other_cells`, but not the mesh.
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
