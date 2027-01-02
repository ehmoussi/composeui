"""The 3D mesh view, the mesh it shows, its fields and its camera."""

from __future__ import annotations

import enum
import hashlib
import json
import math
import re
from collections import Counter
from string import Formatter
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, NamedTuple, Optional, Protocol, Union

import attrs
from typing_extensions import TypeIs, assert_never, override

from composeui.core._views.base import (
    _COLOR_PATTERN,
    CONVERTER,
    LOGGER,
    OMIT,
    UI_TEXT,
    EnlargeMixin,
    View,
    _check_value_format,
    define_view,
)
from composeui.core.colorscale import ColorScale
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import T, TranslatedText, no_translation

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from numpy.typing import ArrayLike, NDArray
    from vtkmodules.vtkCommonDataModel import (
        vtkDataObject,
        vtkDataSet,
        vtkDataSetAttributes,
        vtkMultiBlockDataSet,
        vtkPartitionedDataSetCollection,
    )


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


def _sha256(parts: Iterable[memoryview]) -> str:
    """Get the SHA-256 of `parts`, each after its length: two lists can't give the same bytes."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.nbytes.to_bytes(8, "little"))
        digest.update(part)
    return digest.hexdigest()


def _read_only(array: NDArray[Any]) -> NDArray[Any]:
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    # in C order: the digests hash its buffer, which an array in Fortran order, such as a
    # transposed one, can't give
    array = np.ascontiguousarray(array)
    array.setflags(write=False)
    return array


def _float_type(*arrays: NDArray[Any]) -> str:
    """Get the type that a field keeps the numbers of `arrays` in, as an app gives them.

    float32 when they all are, half the memory of a large result. Else float64.
    """
    # not `== np.float32`, which is False for the other byte order, such as a binary file's
    is_single = all((array.dtype.kind, array.dtype.itemsize) == ("f", 4) for array in arrays)
    return "float32" if is_single and len(arrays) > 0 else "float64"


class FieldLocation(enum.Enum):
    """Where a mesh's field has its values: per point, per cell, or per corner of each cell."""

    POINTS = "points"
    CELLS = "cells"
    #: a value per corner of each cell, such as a MED file's ELNO field: two cells that share a
    #: point each have their own value there
    CORNERS = "corners"


#: the default names of the components of a field of 2 or 3 components
_AXES: Final = ("X", "Y", "Z")


class MeshField:
    """Values on a mesh's points, cells or cells' corners, such as a temperature or a stress.

    `values` is an array of shape (n,), a value per point, cell or corner, or (n, k), k
    components each, such as a displacement's x, y and z. NaN means "no value": the view
    draws it in grey. `on` says where the values are. On `FieldLocation.CORNERS`, there is a
    row per corner of each cell: the cells in the mesh's order, and the corners of each cell in
    the order of its points. A cell has as many corners as its kind has points, such as 3 for a
    triangle and 8 for a hexahedron: no offsets to give. `component_names`
    names each component in the legend: X, Y and Z by default for 2 or 3 components, else 0, 1,
    2 and so on. The field copies the values and makes them read-only. It keeps float32 values
    as they are, and makes other numbers float64.
    """

    __slots__ = ("_component_names", "_digest", "_on", "_values")

    def __init__(
        self,
        values: ArrayLike,
        on: FieldLocation,
        component_names: Optional[Sequence[str]] = None,
    ) -> None:
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        array = np.array(values)
        if array.dtype.kind not in "iuf":
            msg = f"Cannot make a field of {array.dtype} values: give numbers."
            raise ValueError(msg)
        if array.ndim not in (1, _TABLE) or (array.ndim == _TABLE and array.shape[1] == 0):
            msg = f"Cannot make a field of values of shape {array.shape}: give (n,) or (n, k)."
            raise ValueError(msg)
        array = array.astype(_float_type(array), copy=False)
        if np.isinf(array).any():
            msg = "Cannot make a field of infinite values: give NaN where there is no value."
            raise ValueError(msg)
        self._values = _read_only(array)
        self._on = FieldLocation(on)
        count = 1 if array.ndim == 1 else array.shape[1]
        if component_names is None:
            names = _AXES[:count] if count in (_PLANE, _SPACE) else tuple(map(str, range(count)))
        else:
            names = tuple(component_names)
            if len(names) != count:
                msg = f"Cannot name the {count} components of a field with {len(names)} names."
                raise ValueError(msg)
        self._component_names: tuple[str, ...] = names
        self._digest: Optional[str] = None

    def __copy__(self) -> MeshField:
        return self  # read-only: a copy would be the same

    def __deepcopy__(self, _memo: dict[int, object]) -> MeshField:
        return self

    @override
    def __reduce__(self) -> tuple[type[MeshField], tuple[object, ...]]:
        return (MeshField, (self._values, self._on, self._component_names))

    @property
    def values(self) -> NDArray[Any]:
        """Get the values, an array of shape (n,) or (n, k), of float32 or float64."""
        return self._values

    @property
    def on(self) -> FieldLocation:
        """Get where the field has its values: on the points, the cells or the cells' corners."""
        return self._on

    @property
    def component_names(self) -> tuple[str, ...]:
        """Get the name of each component, one for a field of shape (n,)."""
        return self._component_names

    @property
    def component_count(self) -> int:
        """Get the count of components: 1 for a field of shape (n,)."""
        return len(self._component_names)

    @property
    def digest(self) -> str:
        """Get the SHA-256 of the field, in hexadecimal: its place, components, type and values.

        Made on its first read, then kept: a view reads the digest of the field it shows only.
        """
        if self._digest is None:
            names, kind = list(self._component_names), self._values.dtype.name
            header = json.dumps([self._on.value, names, kind]).encode()
            self._digest = _sha256([memoryview(header), self._values.data])
        return self._digest

    def component_values(self, component: Optional[int]) -> Optional[NDArray[Any]]:
        """Get the values of `component`, or the magnitude for None; None past the last one.

        A field of one component has no magnitude: None gives its values, as 0 does.
        """
        return _component(self._values.reshape(len(self._values), self.component_count), component)


def _component(rows: NDArray[Any], component: Optional[int]) -> Optional[NDArray[Any]]:
    """Get a component of `rows` of a field, as `MeshField.component_values`."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if component is None:
        if rows.shape[1] == 1:
            return rows[:, 0]
        # in float64: float32 squares would round, and pass the largest float32 past 1.8e19
        magnitude: NDArray[Any] = np.sqrt(np.square(rows, dtype=np.float64).sum(axis=1))
        return magnitude
    if not 0 <= component < rows.shape[1]:
        return None
    return rows[:, component]


class _MeshShape:
    """The points, cells and groups of a mesh: the meshes that `with_fields` makes share them.

    `Mesh` says what the arrays are.
    """

    __slots__ = ("_digest", "cells", "groups", "points")

    def __init__(
        self,
        points: ArrayLike,
        cells: Mapping[CellType, ArrayLike],
        groups: Mapping[str, ArrayLike],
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
        self.points = _read_only(coordinates)
        self.cells: Mapping[CellType, NDArray[Any]] = MappingProxyType(
            {
                CellType(kind): self._cell_array(CellType(kind), indices)
                for kind, indices in cells.items()
            }
        )
        cell_count = self.cell_count
        self.groups: Mapping[str, NDArray[Any]] = MappingProxyType(
            {name: self._group_array(name, numbers, cell_count) for name, numbers in groups.items()}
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
        if array.min() < 0 or array.max() >= len(self.points):
            msg = f"Cannot make {kind.value} cells of points outside 0 to {len(self.points) - 1}."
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
        return _read_only(_sorted_once(array.astype(np.int64)))

    @override
    def __reduce__(self) -> tuple[type[_MeshShape], tuple[object, ...]]:
        # pickled once for all the meshes that share it, as a session's views can hold several
        return (_MeshShape, (self.points, dict(self.cells), dict(self.groups)))

    @property
    def digest(self) -> str:
        """Get the SHA-256 of the points, cells and groups, in hexadecimal (`Mesh.digest`)."""
        if self._digest is None:
            # the count of kinds tells where the groups start: one can have a kind's name
            parts = [self.points.data, memoryview(str(len(self.cells)).encode())]
            for kind, indices in self.cells.items():
                parts += [memoryview(kind.value.encode()), indices.data]
            for name, numbers in self.groups.items():
                parts += [memoryview(name.encode()), numbers.data]
            self._digest = _sha256(parts)  # once: a mesh doesn't change
        return self._digest

    @property
    def cell_count(self) -> int:
        """Get the count of cells of every kind."""
        return sum(len(indices) for indices in self.cells.values())


class Mesh:
    """Points in space, the cells that join them, and named groups of cells.

    `points` is an array of shape (n, 3), or (n, 2) for a mesh in the plane z = 0. `cells` maps
    each `CellType` to an array of shape (m, k): a row per cell, the indices of its k points,
    in the order of VTK and meshio. The cells are numbered across the kinds, in the order of
    `cells`. A group maps its name to the numbers of its cells, e.g. the faces where a load
    applies. `fields` maps a name to a `MeshField`, values on the points, the cells or their
    corners, which a `MeshView` colors the mesh by. The mesh copies the arrays and makes them
    read-only: assign a new mesh to change it. `with_fields` makes one with other fields, without
    another copy of the points and cells. `from_meshlane`, `from_medcoupling`, `from_mefikit`
    and `from_vtk` make a mesh of the mesh of another library.

    It needs NumPy, which the `mesh` extra installs.
    """

    __slots__ = ("_fields", "_shape")

    def __init__(
        self,
        points: ArrayLike,
        cells: Mapping[CellType, ArrayLike],
        groups: Optional[Mapping[str, ArrayLike]] = None,
        fields: Optional[Mapping[str, MeshField]] = None,
    ) -> None:
        self._shape = _MeshShape(points, cells, groups or {})
        self._fields = self._checked_fields(fields or {})

    def with_fields(self, fields: Mapping[str, MeshField]) -> Mesh:
        """Get a mesh of the same points, cells and groups, with `fields` in place of its own.

        The two meshes share their points, cells and groups, so that a new mesh for each step of
        a computation, or for a field made when the user asks for it, takes the memory of its
        fields alone. To keep the fields of this mesh too, give them with the others:
        ``mesh.with_fields({**mesh.fields, "Displacement": displacement})``.
        """
        return self._of_shape(self._shape, fields)

    @classmethod
    def _of_shape(cls, shape: _MeshShape, fields: Mapping[str, MeshField]) -> Mesh:
        mesh = cls.__new__(cls)
        mesh._shape = shape  # noqa: SLF001 (its own class, whose `__init__` would copy)
        mesh._fields = mesh._checked_fields(fields)  # noqa: SLF001 (the same)
        return mesh

    def _checked_fields(self, fields: Mapping[str, MeshField]) -> Mapping[str, MeshField]:
        cell_count = self.cell_count  # once: a mesh can have many fields
        return MappingProxyType(
            {name: self._checked_field(name, field, cell_count) for name, field in fields.items()}
        )

    def _checked_field(self, name: str, field: object, cell_count: int) -> MeshField:
        if not name:
            msg = "Cannot name a mesh's field with an empty name."
            raise ValueError(msg)
        if not isinstance(field, MeshField):
            msg = f"Cannot make the field {name!r} of a {type(field).__name__}: give a MeshField."
            raise TypeError(msg)
        if field.on is FieldLocation.POINTS:
            count, where = len(self._shape.points), "points"
        elif field.on is FieldLocation.CELLS:
            count, where = cell_count, "cells"
        elif field.on is FieldLocation.CORNERS:
            count = sum(
                len(indices) * kind.point_count for kind, indices in self._shape.cells.items()
            )
            where = "cell corners"
        else:
            assert_never(field.on)
        if len(field.values) != count:
            msg = (
                f"Cannot make the field {name!r} of {len(field.values)} values on the mesh's"
                f" {count} {where}."
            )
            raise ValueError(msg)
        return field

    def __copy__(self) -> Mesh:
        return self  # read-only: a copy would be the same

    def __deepcopy__(self, _memo: dict[int, object]) -> Mesh:
        return self  # as `child` copies its views' defaults

    @override
    def __reduce__(self) -> tuple[Callable[..., Mesh], tuple[object, ...]]:
        # its arrays, as a session saved by `session_idle` pickles its views
        return (Mesh._of_shape, (self._shape, dict(self._fields)))

    @property
    def points(self) -> NDArray[Any]:
        """Get the points, an array of shape (n, 3)."""
        return self._shape.points

    @property
    def cells(self) -> Mapping[CellType, NDArray[Any]]:
        """Get the cells of each kind, an array of shape (m, k) per kind."""
        return self._shape.cells

    @property
    def groups(self) -> Mapping[str, NDArray[Any]]:
        """Get the groups: the sorted numbers of each one's cells."""
        return self._shape.groups

    @property
    def fields(self) -> Mapping[str, MeshField]:
        """Get the fields, by name."""
        return self._fields

    @property
    def digest(self) -> str:
        """Get the SHA-256 of the points, cells and groups, in hexadecimal: a digest per mesh.

        Each field has its own (`MeshField.digest`): two meshes that differ only by their fields
        have the same surfaces.
        """
        return self._shape.digest

    @property
    def cell_count(self) -> int:
        """Get the count of cells of every kind."""
        return self._shape.cell_count

    def bounds(self) -> Optional[tuple[float, float, float, float, float, float]]:
        """Get x_min, x_max, y_min, y_max, z_min, z_max of the points; None without points."""
        return _points_box(self._shape.points) if len(self._shape.points) > 0 else None

    def group_cells(self, names: Iterable[str]) -> NDArray[Any]:
        """Get the sorted numbers of the cells in any of the groups `names` that the mesh has."""
        import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

        arrays = [self._shape.groups[name] for name in names if name in self._shape.groups]
        return _sorted_once(np.concatenate(arrays)) if arrays else np.zeros(0, dtype=np.int64)

    @classmethod
    def from_meshlane(cls, mesh: MeshioMeshLike, fields: Optional[Iterable[str]] = None) -> Mesh:
        """Make a mesh of a meshlane `Mesh`, or of a meshio one, its cell sets as groups.

        `fields` names the point data and cell data to keep as fields. None keeps each one that
        holds numbers, except meshlane's own data: ``point_tags``, ``cell_tags``, and the names
        with a colon, such as ``gmsh:physical``. It also leaves out VTK's own arrays, whose names
        start with ``vtk``. When the point data and the cell data have the same name, the field
        is the point data. A cell without a value in its block has NaN. A field of a MED file
        names its components, and meshlane makes a field per time step, such as
        ``DEPL[1] - 1.5``. Cell data with several values per cell, such as a MED file's ELNO or
        ELGA field, is left out, and raises a `ValueError` if `fields` names it.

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
        point_data, cell_data = mesh.point_data, mesh.cell_data
        available = [*point_data, *(name for name in cell_data if name not in point_data)]

        def by_default(name: str) -> bool:
            if name in _MESHIO_OWN_DATA or ":" in name or name.startswith("vtk"):
                return False
            return _colorable([point_data[name]] if name in point_data else cell_data[name])

        components = _med_component_names(mesh.field_data)
        source_fields: dict[str, _SourceField] = {}
        for name in _picked(fields, available, by_default):
            if name in point_data:
                on, values = FieldLocation.POINTS, np.asarray(point_data[name])
            else:
                on, values = (
                    FieldLocation.CELLS,
                    _block_values(name, blocks, cell_data[name], first),
                )
            step = _MED_STEP.fullmatch(name)
            names = components.get(name if step is None else step[1])
            source_fields[name] = _SourceField(on, values, _named(values, names))
        return _gathered(mesh.points, parts, first, groups, source_fields)

    @classmethod
    def from_medcoupling(
        cls,
        mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike, MedFileMeshLike],
        fields: Iterable[MedCouplingFieldLike] = (),
    ) -> Mesh:
        """Make a mesh of a MEDCoupling mesh, such as a `MEDCouplingUMesh` or a `MEDFileUMesh`.

        `fields` are fields on the mesh's nodes, cells, or each cell's nodes (MED's ELNO, a
        field on `FieldLocation.CORNERS`), a `MEDCouplingFieldDouble` each, such
        as ``ReadField(path, name, iteration, order)`` reads, or
        ``MEDFileFields.New(path)[name][step].field(mesh)`` gives, ``step`` the position of the
        step, such as -1 for the last. A `MEDFileFields` itself raises a `TypeError`. A field
        keeps its name, and its components their names without the unit. A field on the cells
        of a level of a `MEDFileUMesh` has values on that level's cells, and NaN on the other
        levels' cells. A field on a part of a level's cells, which a MED file's profile lists,
        has NaN on the level's other cells too: its mesh must have the level's points, as both
        ways above give it. A field on each cell's nodes keeps the values of the cell's corners
        only, not those of a cell of higher order's other nodes. A field on Gauss points raises a
        `ValueError`.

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
                    level,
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
            else [(0, "the mesh", _unstructured(mesh), {})]
        )
        parts: list[_Part] = []
        groups: dict[str, list[NDArray[Any]]] = {}
        #: the number of the first cell, the count of cells and the name of each level
        spans: dict[int, tuple[int, int, str]] = {}
        level_meshes: dict[int, MedCouplingUMeshLike] = {}
        first = 0
        for level, where, level_mesh, level_groups in levels:
            level_meshes[level] = level_mesh
            count = _medcoupling_parts(level_mesh, first, parts)
            for name, numbers in level_groups.items():
                groups.setdefault(name, []).append(_in_block(name, numbers, first, count, where))
            spans[level] = (first, count, where)
            first += count
        if hasattr(fields, "getTypeOfField"):
            # a field is iterable: it would give a field of each of its cells
            msg = "Cannot take fields=, a field: give a list of fields, [field]."
            raise TypeError(msg)
        source_fields: dict[str, _SourceField] = {}
        for field in fields:
            if not hasattr(field, "getTypeOfField"):
                msg = (
                    f"Cannot make a field of a {type(field).__name__}: give a"
                    " MEDCouplingFieldDouble, such as ReadField(path, name, iteration, order)"
                    " reads, or MEDFileFields.New(path)[name][step].field(mesh) gives."
                )
                raise TypeError(msg)
            name = field.getName()
            if name in source_fields:
                msg = f"Cannot make two fields named {name!r}: give each field its own name."
                raise ValueError(msg)
            kind = field.getTypeOfField()
            if kind == _ON_NODES:
                on, values = FieldLocation.POINTS, field.getArray().toNumPyArray()
            elif kind == _ON_CELLS:
                level = _field_level(mesh, field)
                _check_level(name, spans, level)
                values = _level_values(name, field, level_meshes[level], spans[level], first)
                on = FieldLocation.CELLS
            elif kind == _ON_CELL_NODES:
                level = _field_level(mesh, field)
                _check_level(name, spans, level)
                values = _corner_values(name, field, level_meshes[level], spans[level], first)
                on = FieldLocation.CORNERS
            else:
                values_of = _MEDCOUPLING_FIELD_NAMES.get(kind, f"type {kind}")
                msg = (
                    f"Cannot make the field {name!r} of MEDCoupling's {values_of} values: give a"
                    " field on the nodes, the cells or each cell's nodes."
                )
                raise ValueError(msg)
            infos = field.getArray().getInfoOnComponents()
            names = [_without_unit(info) for info in infos] if any(infos) else None
            source_fields[name] = _SourceField(on, values, names)
        # the levels share their points; a file of points only has nothing to draw
        points = _med_points(levels[0][2].getCoords()) if levels else np.zeros((0, _SPACE))
        return _gathered(points, parts, first, groups, source_fields)

    @classmethod
    def from_mefikit(cls, umesh: MefikitUMeshLike, fields: Optional[Iterable[str]] = None) -> Mesh:
        """Make a mesh of a mefikit `UMesh`, with its groups and its fields.

        `fields` names the fields to keep. None keeps each one that holds numbers. A field has
        values on the cells: mefikit has no field on the points, and its MED reader leaves them
        out. A cell without a value in its block has NaN. mefikit makes a field per time step,
        such as ``TEMP_step_1_time_1.5``.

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
        # values() makes new arrays on each call: once per field
        umesh_fields = {name: field.values() for name, field in umesh.fields.items()}
        source_fields: dict[str, _SourceField] = {}
        for name in _picked(
            fields, list(umesh_fields), lambda name: _colorable(umesh_fields[name].values())
        ):
            per_block = umesh_fields[name]
            values = _block_values(
                name, list(blocks.values()), [per_block.get(block) for block in blocks], first
            )
            source_fields[name] = _SourceField(FieldLocation.CELLS, values, None)
        return _gathered(umesh.coords(), parts, first, groups, source_fields)

    @classmethod
    def from_vtk(
        cls,
        dataset: VtkDataSetLike,
        groups: Iterable[str] = (),
        fields: Optional[Iterable[str]] = None,
    ) -> Mesh:
        """Make a mesh of a VTK dataset, such as a `vtkUnstructuredGrid`, or of its blocks.

        Another dataset, such as a `vtkPolyData` or a `vtkImageData`, becomes a
        `vtkUnstructuredGrid` first. A PyVista dataset is a VTK dataset too. Each name of
        `groups` names an array of the dataset's cell data that holds booleans, or the 0s and
        1s that VTK keeps booleans as: the group of the cells where it is true, or 1. `fields`
        names the arrays of the point data and the cell data to keep as fields. None keeps
        each one that holds numbers, but not the groups' arrays. It also leaves out VTK's own
        arrays, whose names start with ``vtk``, such as ``vtkOriginalCellIds``. When the point
        data and the cell data have the same name, the field is the point data.

        Each block of a `vtkMultiBlockDataSet` or a `vtkPartitionedDataSetCollection` becomes a
        group with the block's name. When blocks inside different blocks have the same name,
        the names of the blocks around each one come first, such as ``"Side Sets/inlet"``.
        Blocks of the same name side by side make one group. A block without a name is
        ``"Block 0"``, from its position, and a block without cells to draw is left out. The
        blocks share a point that has the same coordinates in each, and the same global id when
        VTK gives one, unless a field has two values there: each block then keeps its own. A
        cell that two blocks have on shared points is one cell in both groups, with the values
        of the first one. A field has NaN in a block that doesn't have it. None for `fields`
        leaves out a field that has other components in another block.

        A cell of higher order keeps its corners, and a vertex cell is left out. A polygon, a
        polyhedron or another kind of cell raises a `ValueError`: split them into triangles and
        tetrahedra first, with a `vtkDataSetTriangleFilter`, or PyVista's ``triangulate()``. A
        wedge whose first triangle turns away from its other triangle, as VTK 9.6 turns them, is
        turned over.

        It needs VTK, which the `vtk` extra installs.
        """
        from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (the vtk extra's)
            vtkDataSet,
            vtkMultiBlockDataSet,
            vtkPartitionedDataSetCollection,
        )

        _check_group_names(groups)
        if isinstance(dataset, vtkDataSet):
            blocks = [_vtk_block((), dataset)]
        elif isinstance(dataset, (vtkMultiBlockDataSet, vtkPartitionedDataSetCollection)):
            found = (_vtk_block(path, leaf) for path, leaf in _vtk_leaves(dataset))
            blocks = [block for block in found if _is_drawn(block.cells.types)]
        else:
            msg = (
                f"Cannot make a mesh of a {dataset.GetClassName()}: give a vtkDataSet, such as a"
                " vtkUnstructuredGrid, a vtkMultiBlockDataSet or a"
                " vtkPartitionedDataSetCollection."
            )
            raise TypeError(msg)
        return _vtk_mesh(blocks, list(groups), fields)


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
    @property
    def point_data(self) -> Mapping[str, ArrayLike]: ...
    @property
    def cell_data(self) -> Mapping[str, Sequence[Optional[ArrayLike]]]: ...
    @property
    def field_data(self) -> Mapping[str, Any]: ...


class MedCouplingArrayLike(Protocol):
    """A MEDCoupling array: a `DataArrayDouble` or a `DataArrayInt`."""

    def toNumPyArray(self, /) -> NDArray[Any]: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingUMeshLike(Protocol):
    """A MEDCoupling `MEDCouplingUMesh`: points, and the cells of one dimension."""

    def getCoords(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def getNodalConnectivity(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def getNodalConnectivityIndex(self, /) -> MedCouplingArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def areCellsIncludedIn(  # noqa: N802 (MEDCoupling's name)
        self, other: MedCouplingUMeshLike, comparison: int, /
    ) -> tuple[bool, MedCouplingArrayLike]: ...


class MedCouplingFieldArrayLike(MedCouplingArrayLike, Protocol):
    """The values of a MEDCoupling field: a `DataArrayDouble`, with its components' infos."""

    def getInfoOnComponents(self, /) -> Sequence[str]: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingFieldMeshLike(MedCouplingUMeshLike, Protocol):
    """The mesh of a MEDCoupling field: its cells are read only for a part of a level's cells."""

    def getMeshDimension(self, /) -> int: ...  # noqa: N802 (MEDCoupling's name)
    def getNumberOfCells(self, /) -> int: ...  # noqa: N802 (MEDCoupling's name)
    def clone(self, deep: bool, /) -> MedCouplingFieldMeshLike: ...
    def setCoords(self, coords: MedCouplingArrayLike, /) -> None: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingFieldLike(Protocol):
    """A MEDCoupling `MEDCouplingFieldDouble`: values on a mesh's nodes or cells."""

    def getName(self, /) -> str: ...  # noqa: N802 (MEDCoupling's name)
    def getTypeOfField(self, /) -> int: ...  # noqa: N802 (MEDCoupling's name)
    def getArray(self, /) -> MedCouplingFieldArrayLike: ...  # noqa: N802 (MEDCoupling's name)
    def getMesh(self, /) -> MedCouplingFieldMeshLike: ...  # noqa: N802 (MEDCoupling's name)


class MedCouplingStructuredLike(Protocol):
    """A structured MEDCoupling mesh, such as a `MEDCouplingCMesh`: its cells unstructured."""

    def buildUnstructured(self, /) -> MedCouplingUMeshLike: ...  # noqa: N802 (MEDCoupling's name)


class MedFileMeshLike(Protocol):
    """A MEDCoupling `MEDFileUMesh` or `MEDFileCMesh`: the cells of each level, and their groups."""

    def getMeshDimension(self, /) -> int: ...  # noqa: N802 (MEDCoupling's name)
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


class MefikitFieldLike(Protocol):
    """A field of a mefikit mesh: its values in each block."""

    def values(self, /) -> Mapping[str, ArrayLike]: ...


class MefikitFieldsLike(Protocol):
    """The fields of a mefikit mesh, by name."""

    def items(self, /) -> Iterable[tuple[str, MefikitFieldLike]]: ...


class MefikitUMeshLike(Protocol):
    """A mefikit `UMesh`: points, a block of cells per kind, named groups and fields of cells."""

    def coords(self, /) -> ArrayLike: ...
    def blocks(self, /) -> Mapping[str, Any]: ...
    @property
    def groups(self) -> Mapping[str, MefikitGroupLike]: ...
    @property
    def fields(self) -> MefikitFieldsLike: ...


class VtkDataSetLike(Protocol):
    """A VTK dataset, such as a `vtkUnstructuredGrid`, or another VTK data object."""

    def GetClassName(self, /) -> str: ...  # noqa: N802 (VTK's name)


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
#: where a MEDCoupling field has its values (its `TypeOfField`): on the cells, the nodes, or
#: each cell's nodes (ON_GAUSS_NE, MED's ELNO)
_ON_CELLS, _ON_NODES, _ON_CELL_NODES = 0, 1, 3
#: the names of the other places, for the error
_MEDCOUPLING_FIELD_NAMES: Final = {
    2: "ON_GAUSS_PT",
    4: "ON_NODES_KR",
    5: "ON_NODES_FE",
}
#: a component's info in MEDCoupling: its name, then its unit in brackets, such as "DX [m]"
_UNIT: Final = re.compile(r"\s*\[[^\]]*\]\s*$")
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


class _VtkCells(NamedTuple):
    """The points and the cells of a VTK grid, as arrays."""

    #: the coordinates of each point
    points: NDArray[Any]
    #: the VTK type of each cell
    types: NDArray[Any]
    #: the points of the cells, one cell after the other
    connectivity: NDArray[Any]
    #: the place of each cell's first point in `connectivity`
    starts: NDArray[Any]


def _check_group_names(groups: Iterable[str]) -> None:
    if isinstance(groups, str):
        msg = f"Cannot take groups={groups!r}, a name: give a list of names, [{groups!r}]."
        raise TypeError(msg)


class _VtkBlock(NamedTuple):
    """A dataset of VTK, alone or a block of others, as arrays."""

    #: the names of the blocks around it, then its own; empty for a dataset alone
    path: tuple[str, ...]
    cells: _VtkCells
    #: the global id of each point, the same in each block that has the point, if VTK gives it
    point_ids: Optional[NDArray[Any]]
    #: the named arrays of numbers
    point_data: Mapping[str, NDArray[Any]]
    cell_data: Mapping[str, NDArray[Any]]


def _is_drawn(types: NDArray[Any]) -> bool:
    """Tell whether cells of the VTK types `types` have more to draw than vertices."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    vertices = [code for code, (kind, _corners) in _VTK_KINDS.items() if kind is None]
    return not np.isin(types, vertices).all()


def _vtk_leaves(
    tree: Union[vtkMultiBlockDataSet, vtkPartitionedDataSetCollection], path: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], vtkDataSet]]:
    """Get the datasets of a tree of blocks, each with the names of its blocks from the root.

    The partitions of a block, such as those of a parallel computation, have its path.
    """
    from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (the vtk extra's)
        vtkCompositeDataSet,
        vtkDataSet,
        vtkMultiBlockDataSet,
        vtkPartitionedDataSet,
    )

    blocks = (
        [tree.GetBlock(index) for index in range(tree.GetNumberOfBlocks())]
        if isinstance(tree, vtkMultiBlockDataSet)
        else [
            tree.GetPartitionedDataSet(index)
            for index in range(tree.GetNumberOfPartitionedDataSets())
        ]
    )
    for index, block in enumerate(blocks):
        # GetMetaData alone would add metadata to the user's dataset
        has_name = tree.HasMetaData(index)
        name = tree.GetMetaData(index).Get(vtkCompositeDataSet.NAME()) if has_name else None
        block_path = (*path, name or f"Block {index}")
        # the only tree that VTK takes inside another one
        if isinstance(block, vtkMultiBlockDataSet):
            yield from _vtk_leaves(block, block_path)
            continue
        leaves: list[vtkDataObject] = (
            [block.GetPartition(number) for number in range(block.GetNumberOfPartitions())]
            if isinstance(block, vtkPartitionedDataSet)
            else [block]
        )
        # an empty block is None, and a table has no cells
        yield from ((block_path, leaf) for leaf in leaves if isinstance(leaf, vtkDataSet))


def _vtk_block(path: tuple[str, ...], dataset: vtkDataSet) -> _VtkBlock:
    """Get the arrays of a dataset, once made a `vtkUnstructuredGrid`."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)
    from vtkmodules.util.numpy_support import vtk_to_numpy  # noqa: PLC0415 (the vtk extra's)
    from vtkmodules.vtkCommonCore import vtkVersion  # noqa: PLC0415 (the vtk extra's)
    from vtkmodules.vtkCommonDataModel import vtkUnstructuredGrid  # noqa: PLC0415 (the same)
    from vtkmodules.vtkFiltersCore import vtkAppendFilter  # noqa: PLC0415 (the vtk extra's)

    grid = dataset
    if not isinstance(grid, vtkUnstructuredGrid):
        # copies the points, the cells and their data into a vtkUnstructuredGrid
        append = vtkAppendFilter()
        append.AddInputData(dataset)
        append.Update()
        grid = append.GetOutput()
    point_count, links = grid.GetNumberOfPoints(), grid.GetCells()
    # GetCellTypes() gives the array from VTK 9.6, which deprecates GetCellTypesArray(); an
    # older VTK, such as ParaView's, has only GetCellTypesArray()
    version = (vtkVersion.GetVTKMajorVersion(), vtkVersion.GetVTKMinorVersion())
    types = grid.GetCellTypes() if version >= (9, 6) else grid.GetCellTypesArray()
    cells = _VtkCells(
        # a grid without points has no array of coordinates
        vtk_to_numpy(grid.GetPoints().GetData()) if point_count else np.zeros((0, _SPACE)),
        vtk_to_numpy(types),
        vtk_to_numpy(links.GetConnectivityArray()),
        vtk_to_numpy(links.GetOffsetsArray())[:-1],
    )
    ids = grid.GetPointData().GetGlobalIds()
    return _VtkBlock(
        path,
        cells,
        None if ids is None else vtk_to_numpy(ids),
        _vtk_arrays(grid.GetPointData()),
        _vtk_arrays(grid.GetCellData()),
    )


def _vtk_arrays(data: vtkDataSetAttributes) -> dict[str, NDArray[Any]]:
    """Get the named arrays of numbers of a grid's point data or cell data."""
    from vtkmodules.util.numpy_support import vtk_to_numpy  # noqa: PLC0415 (the vtk extra's)
    from vtkmodules.vtkCommonCore import (  # noqa: PLC0415 (the vtk extra's)
        VTK_BIT,
        vtkUnsignedCharArray,
    )

    arrays: dict[str, NDArray[Any]] = {}
    for index in range(data.GetNumberOfArrays()):
        # None for another array, of strings say
        array = data.GetArray(index)
        if array is None or not array.GetName():
            continue
        name = array.GetName()
        # a VTK before 9.6 makes no NumPy array of bits, such as a mask's: bytes first
        if array.GetDataType() == VTK_BIT:
            as_bytes = vtkUnsignedCharArray()
            as_bytes.DeepCopy(array)
            array = as_bytes
        arrays[name] = vtk_to_numpy(array)
    return arrays


def _vtk_mesh(
    blocks: Sequence[_VtkBlock], groups: Sequence[str], fields: Optional[Iterable[str]]
) -> Mesh:
    """Make a mesh of the blocks of a VTK dataset, or of the only one."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    point_names = list(dict.fromkeys(name for block in blocks for name in block.point_data))
    cell_names = list(dict.fromkeys(name for block in blocks for name in block.cell_data))
    mesh_groups = _vtk_groups(blocks, groups, cell_names)

    def arrays_of(name: str) -> list[Optional[NDArray[Any]]]:
        on_points = name in point_names
        return [(block.point_data if on_points else block.cell_data).get(name) for block in blocks]

    def by_default(name: str) -> bool:
        # a group's array is no field, but a point array of the same name is
        if name.startswith("vtk") or (name in groups and name not in point_names):
            return False
        arrays = arrays_of(name)
        shapes = {array.shape[1:] for array in arrays if array is not None}
        return _colorable(arrays) and len(shapes) == 1

    available = [*point_names, *(name for name in cell_names if name not in point_names)]
    point_counts = [len(block.cells.points) for block in blocks]
    cell_counts = [len(block.cells.types) for block in blocks]
    values = {
        name: _joined_values(
            name, arrays_of(name), point_counts if name in point_names else cell_counts
        )
        for name in _picked(fields, available, by_default)
    }
    cells = _joined_cells(blocks)
    if len(blocks) > 1:
        on_points = [name for name in values if name in point_names]
        points = _shared_points(blocks, cells.points, [values[name] for name in on_points])
        cells = cells._replace(
            points=cells.points[points.kept], connectivity=points.numbers[cells.connectivity]
        )
        values.update(
            {name: _first_values(values[name], points.copies)[points.kept] for name in on_points}
        )
        parts, copies = _cells_once(_vtk_parts(cells), points)
        values.update(
            {name: _first_values(values[name], copies) for name in values if name not in on_points}
        )
        # a cell left out is, in each of its groups, the same cell of the first block
        first = np.arange(len(cells.types))
        first[copies.numbers] = copies.firsts
        mesh_groups = {
            name: [first[numbers] for numbers in arrays] for name, arrays in mesh_groups.items()
        }
    else:
        parts = _vtk_parts(cells)
    source_fields = {
        name: _SourceField(
            FieldLocation.POINTS if name in point_names else FieldLocation.CELLS, array, None
        )
        for name, array in values.items()
    }
    return _gathered(cells.points, parts, len(cells.types), mesh_groups, source_fields)


def _vtk_groups(
    blocks: Sequence[_VtkBlock], groups: Sequence[str], cell_names: Sequence[str]
) -> dict[str, list[NDArray[Any]]]:
    """Get the numbers of the cells of each group: the named blocks, then the arrays `groups`.

    The cells are numbered across the blocks, in their order.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    mesh_groups: dict[str, list[NDArray[Any]]] = {}
    names = _block_names([block.path for block in blocks])
    first = 0
    for block, block_name in zip(blocks, names):
        count = len(block.cells.types)
        if block_name is not None:
            mesh_groups.setdefault(block_name, []).append(np.arange(first, first + count))
        first += count
    for name in groups:
        if name in names:
            msg = f"Cannot make two groups named {name!r}, of a block and of an array."
            raise ValueError(msg)
        if name not in cell_names:
            found = ", ".join(map(repr, cell_names)) or "none"
            msg = f"Cannot find the group {name!r}: the arrays of the cell data are {found}."
            raise ValueError(msg)
        mesh_groups[name] = []
        first = 0
        for block in blocks:
            count = len(block.cells.types)
            if name in block.cell_data:
                chosen = _vtk_chosen(name, block.cell_data[name], count)
                mesh_groups[name].append(chosen + first)
            first += count
    return mesh_groups


def _block_names(paths: Sequence[tuple[str, ...]]) -> list[Optional[str]]:
    """Get the group's name of each block: its own, or its whole path when others have it too."""
    counts = Counter(path[-1] for path in dict.fromkeys(paths) if path)
    return [
        None if not path else path[-1] if counts[path[-1]] == 1 else "/".join(path)
        for path in paths
    ]


def _vtk_chosen(name: str, chosen: NDArray[Any], count: int) -> NDArray[Any]:
    """Get the numbers of the cells of the group `name`: where its array `chosen` is 1."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if chosen.shape != (count,):
        msg = (
            f"Cannot make the group {name!r} of cell data of shape {chosen.shape}: give a"
            f" value per cell, of shape {(count,)}."
        )
        raise ValueError(msg)
    # VTK keeps booleans as 0s and 1s
    if chosen.dtype.kind not in "iu" or not np.isin(chosen, (0, 1)).all():
        msg = (
            f"Cannot make the group {name!r} of {chosen.dtype} cell data: give booleans,"
            " or 0s and 1s."
        )
        raise ValueError(msg)
    return np.flatnonzero(chosen)


def _joined_cells(blocks: Sequence[_VtkBlock]) -> _VtkCells:
    """Get the points and the cells of the blocks, one block after the other."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if len(blocks) == 1:
        return blocks[0].cells
    points: list[NDArray[Any]] = [np.zeros((0, _SPACE), dtype=np.float32)]
    types: list[NDArray[Any]] = [np.zeros(0, dtype=np.uint8)]
    connectivity: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    starts: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    first_point = first_place = 0
    for block in blocks:
        cells = block.cells
        points.append(cells.points)
        types.append(cells.types)
        connectivity.append(cells.connectivity.astype(np.int64) + first_point)
        starts.append(cells.starts.astype(np.int64) + first_place)
        first_point += len(cells.points)
        first_place += len(cells.connectivity)
    return _VtkCells(*map(np.concatenate, (points, types, connectivity, starts)))


def _joined_values(
    name: str, arrays: Sequence[Optional[NDArray[Any]]], counts: Sequence[int]
) -> NDArray[Any]:
    """Get the values of a field, an array per block: NaN on a block of `counts` without one."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if len(arrays) == 1 and arrays[0] is not None:
        return arrays[0]
    given = [array for array in arrays if array is not None]
    shapes = sorted({array.shape[1:] for array in given})
    if len(shapes) > 1:
        msg = (
            f"Cannot make the field {name!r}: its blocks have {math.prod(shapes[0])} and"
            f" {math.prod(shapes[1])} components."
        )
        raise ValueError(msg)
    dtype = np.result_type(*given) if len(given) == len(arrays) else _float_type(*given)
    for array, count in zip(arrays, counts):
        # vtkIOSSReader gives too many values for a block with the name of another one
        if array is not None and len(array) != count:
            msg = f"Cannot make the field {name!r} of {len(array)} values: its block needs {count}."
            raise ValueError(msg)
    return np.concatenate(
        [
            np.full((count, *shapes[0]), np.nan, dtype=dtype) if array is None else array
            for array, count in zip(arrays, counts)
        ],
        dtype=dtype,
    )


class _Copies(NamedTuple):
    """The points or the cells that several blocks have, numbered across the blocks."""

    #: the number of each one, that of the first block too, from the last to the first
    numbers: NDArray[Any]
    #: the number of the same one in the first block that has it, for each of `numbers`
    firsts: NDArray[Any]


class _SharedPoints(NamedTuple):
    """How the points of several blocks become those of one mesh."""

    #: the numbers of the points that the mesh keeps, across the blocks
    kept: NDArray[Any]
    #: the number in the mesh of each point of the blocks
    numbers: NDArray[Any]
    copies: _Copies


def _equal_runs(columns: Sequence[NDArray[Any]]) -> tuple[NDArray[Any], NDArray[Any]]:
    """Get the order that sorts the rows of `columns`, and which of them equal the one before.

    Equal rows keep their order.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    order = np.lexsort(columns)
    is_equal = np.zeros(len(order), dtype=bool)
    is_equal[1:] = True
    for column in columns:
        ordered = column[order]
        is_equal[1:] &= ordered[1:] == ordered[:-1]
    return order, is_equal


def _shared_points(
    blocks: Sequence[_VtkBlock], points: NDArray[Any], fields: Sequence[NDArray[Any]]
) -> _SharedPoints:
    """Join the points of the blocks that have the same place, id, and values of `fields`.

    A reader of files copies a shared point into each block. Without them joined, the view
    would draw the faces between two blocks. Points that only have the same place, such as
    the two sides of a contact, have other ids, or are twice in one block: they stay apart.
    So do points where a field has two values, such as a stress that jumps between materials.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    columns = list(points.T)
    ids = [block.point_ids for block in blocks if block.point_ids is not None]
    if len(ids) == len(blocks):
        columns.append(np.concatenate(ids))
    order, is_equal = _equal_runs(columns)
    # the points at one place are a run: its number, for each point
    runs = np.empty(len(order), dtype=np.int64)
    ordered_runs = np.cumsum(~is_equal) - 1
    runs[order] = ordered_runs
    starts = order[~is_equal]
    is_apart = np.zeros(len(starts), dtype=bool)
    block_numbers = np.repeat(np.arange(len(blocks)), [len(block.cells.points) for block in blocks])
    in_order = block_numbers[order]
    is_twice = is_equal[1:] & (in_order[1:] == in_order[:-1])
    is_apart[ordered_runs[1:][is_twice]] = True
    is_copy = np.bincount(runs, minlength=len(starts)) > 1

    def copies() -> _Copies:
        numbers = np.flatnonzero((is_copy & ~is_apart)[runs])[::-1]
        return _Copies(numbers, starts[runs[numbers]])

    found = copies()
    # blocks that don't touch have no point to compare
    for values in fields if len(found.numbers) > 0 else ():
        given = values[found.numbers]
        # NaN, a block without the field, takes the value of the others
        differs = (given == given) & (given != _first_values(values, found)[found.firsts])  # noqa: PLR0124 (NaN)
        is_apart[runs[found.numbers[differs.reshape(len(given), -1).any(axis=1)]]] = True
    shared = copies()
    firsts = np.arange(len(points))
    firsts[shared.numbers] = shared.firsts
    kept = np.flatnonzero(firsts == np.arange(len(points)))
    numbers = np.empty(len(points), dtype=np.int64)
    numbers[kept] = np.arange(len(kept))
    return _SharedPoints(kept, numbers[firsts], shared)


def _first_values(values: NDArray[Any], copies: _Copies) -> NDArray[Any]:
    """Get `values` with, on the first of each of the copies, the first of theirs that isn't NaN."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    filled = values.copy()
    given = values[copies.numbers]
    rows, *components = np.nonzero(~np.isnan(given))
    # from the last copy to the first: NumPy keeps the last value assigned to a place
    filled[(copies.firsts[rows], *components)] = given[(rows, *components)]
    return filled


def _vtk_parts(cells: _VtkCells) -> list[_Part]:
    """Get the cells of each VTK type, with their corners in a mesh's order."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    parts: list[_Part] = []
    for code in np.unique(cells.types).tolist():
        if code not in _VTK_KINDS:
            name = f"VTK's {_VTK_NAMES.get(code, f'type {code}')}"
            raise _unknown_cells(
                name,
                "Split them first, with a vtkDataSetTriangleFilter, or triangulate() of a"
                " PyVista dataset.",
            )
        kind, corners = _VTK_KINDS[code]
        if kind is not None:
            numbers = np.flatnonzero(cells.types == code)
            # the cells of a type may differ in size, as Lagrange cells of two orders
            indices = cells.connectivity[cells.starts[numbers, None] + np.array(corners)]
            if kind is CellType.WEDGE:
                indices = _outward_wedges(cells.points, indices)
            parts.append((kind, indices, numbers))
    return parts


def _cells_once(parts: Sequence[_Part], points: _SharedPoints) -> tuple[list[_Part], _Copies]:
    """Get the parts without the cells that a block before has too, and all their copies.

    A solid cell given twice would have no outer face: a face of two cells is inside the mesh.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    is_shared = np.zeros(len(points.kept), dtype=bool)
    is_shared[points.numbers[points.copies.numbers]] = True
    kinds: dict[CellType, list[tuple[NDArray[Any], NDArray[Any]]]] = {}
    for kind, corners, numbers in parts:
        kinds.setdefault(kind, []).append((corners, numbers))
    once: list[_Part] = []
    copy_numbers: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    copy_firsts: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    for kind, kind_parts in kinds.items():
        corners = np.concatenate([part_corners for part_corners, _numbers in kind_parts])
        numbers = np.concatenate([part_numbers for _corners, part_numbers in kind_parts])
        by_number = np.argsort(numbers)
        corners, numbers = corners[by_number], numbers[by_number]
        # few cells have all their corners on points of several blocks
        places = np.flatnonzero(is_shared[corners].all(axis=1))
        order, is_equal = _equal_runs(list(np.sort(corners[places], axis=1).T))
        runs = np.cumsum(~is_equal) - 1
        in_order = numbers[places[order]]
        firsts = in_order[~is_equal][runs]
        is_copy = (np.bincount(runs) > 1)[runs]
        copy_numbers.append(in_order[is_copy])
        copy_firsts.append(firsts[is_copy])
        is_kept = np.ones(len(numbers), dtype=bool)
        is_kept[places[order[is_equal]]] = False
        once.append((kind, corners[is_kept], numbers[is_kept]))
    numbers = np.concatenate(copy_numbers)
    descending = np.argsort(-numbers)
    return once, _Copies(numbers[descending], np.concatenate(copy_firsts)[descending])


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
    connectivity = mesh.getNodalConnectivity().toNumPyArray()
    starts = mesh.getNodalConnectivityIndex().toNumPyArray()[:-1]
    for kind, numbers, corners in _medcoupling_blocks(connectivity, starts):
        indices = connectivity[starts[numbers, None] + 1 + corners]
        parts.append((kind, indices, numbers + first))
    return len(starts)


def _medcoupling_blocks(
    connectivity: NDArray[Any], starts: NDArray[Any]
) -> Iterator[tuple[CellType, NDArray[Any], NDArray[Any]]]:
    """Get each kind of cells of a MEDCoupling mesh, the numbers of its cells and its corners.

    The corners are the places of a cell's corners among its nodes, in VTK's order. A vertex
    has none: it is left out.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    types = connectivity[starts]
    for code in np.unique(types).tolist():
        if code not in _MEDCOUPLING_KINDS:
            cells = f"MEDCoupling's {_MEDCOUPLING_NAMES.get(code, f'type {code}')}"
            raise _unknown_cells(cells)
        kind = _MEDCOUPLING_KINDS[code]
        if kind is not None:
            corners = _MED_CORNERS.get(kind, tuple(range(kind.point_count)))
            yield kind, np.flatnonzero(types == code), np.array(corners)


def _without_unit(info: str) -> str:
    return _UNIT.sub("", info).strip()


def _level_values(
    name: str,
    field: MedCouplingFieldLike,
    level_mesh: MedCouplingUMeshLike,
    span: tuple[int, int, str],
    count: int,
) -> NDArray[Any]:
    """Get the values of a field on the cells of a level, on the mesh's `count` cells.

    A field on a part of the level's cells has NaN on the others.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    first, size, where = span
    array = field.getArray().toNumPyArray()
    field_mesh = field.getMesh()
    if field_mesh.getNumberOfCells() == size:
        return _block_values(name, [span], [array], count)
    numbers = _cells_in_level(name, field_mesh, level_mesh, where)
    part = _block_values(name, [(0, len(numbers), "the field's mesh")], [array], len(numbers))
    values = np.full((count, *part.shape[1:]), np.nan, dtype=part.dtype)
    values[first + numbers] = part
    return values


def _cells_in_level(
    name: str, field_mesh: MedCouplingFieldMeshLike, level_mesh: MedCouplingUMeshLike, where: str
) -> NDArray[Any]:
    """Get the numbers in a level of the cells of a field's mesh, a part of the level's cells.

    MEDCoupling reads a field on a part of a level's cells, which a profile lists, on a mesh of
    these cells and of the level's points, or of a copy of them, as `ReadField` gives it.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if not np.array_equal(
        field_mesh.getCoords().toNumPyArray(), level_mesh.getCoords().toNumPyArray()
    ):
        msg = (
            f"Cannot make the field {name!r} on a part of the cells of {where}: its mesh has"
            f" other points than {where}. Read it with the mesh, such as"
            " MEDFileFields.New(path)[name][step].field(mesh) does."
        )
        raise ValueError(msg)
    # a copy that shares the field mesh's cells and takes the level's points: MEDCoupling
    # compares the cells of two meshes of the same points, the user's mesh left as it is
    shallow = False
    part = field_mesh.clone(shallow)
    part.setCoords(level_mesh.getCoords())
    included, numbers = level_mesh.areCellsIncludedIn(part, _SAME_POINTS)
    if not included:
        msg = f"Cannot make the field {name!r} on cells that are not cells of {where}."
        raise ValueError(msg)
    return numbers.toNumPyArray()


#: `areCellsIncludedIn`'s comparison of two cells: the same points, in any order
_SAME_POINTS: Final = 2


def _field_level(
    mesh: Union[MedCouplingUMeshLike, MedCouplingStructuredLike, MedFileMeshLike],
    field: MedCouplingFieldLike,
) -> int:
    """Get the level of a `MEDFileUMesh` whose cells a field is on, 0 for another mesh."""
    if _is_med_file_mesh(mesh):
        return field.getMesh().getMeshDimension() - mesh.getMeshDimension()
    return 0


def _check_level(name: str, spans: Mapping[int, tuple[int, int, str]], level: int) -> None:
    if level not in spans:
        msg = f"Cannot make the field {name!r} on the cells of level {level}: the mesh has none."
        raise ValueError(msg)


#: the most corners that a cell has: a hexahedron's
_MOST_CORNERS: Final = 8


def _corner_values(
    name: str,
    field: MedCouplingFieldLike,
    level_mesh: MedCouplingUMeshLike,
    span: tuple[int, int, str],
    count: int,
) -> NDArray[Any]:
    """Get the values of a field on each node of the cells of a level, at each cell's corners.

    A row per cell of the mesh's `count` cells, its corners' values in VTK's order and NaN
    after them, as `_gathered` reads a field on the corners: NaN on the other levels' cells, and
    on the level's cells that a field on a part of them doesn't have.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    first, size, where = span
    values = np.asarray(field.getArray().toNumPyArray())
    field_mesh = field.getMesh()
    # the values follow the cells of the field's mesh: the level's, or a part of them
    in_level: NDArray[Any]
    if field_mesh.getNumberOfCells() == size:
        cells, in_level, nodes_of = level_mesh, np.arange(size), f"the cells of {where}"
    else:
        in_level = _cells_in_level(name, field_mesh, level_mesh, where)
        cells, nodes_of = field_mesh, "the cells of the field's mesh"
    connectivity = cells.getNodalConnectivity().toNumPyArray()
    index = cells.getNodalConnectivityIndex().toNumPyArray()
    # a cell's nodes follow its type in the connectivity
    sizes = np.diff(index) - 1
    if len(values) != sizes.sum():
        msg = (
            f"Cannot make the field {name!r} of {len(values)} values on the {sizes.sum()} nodes"
            f" of {nodes_of}."
        )
        raise ValueError(msg)
    offsets = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int64)
    corner_values = np.full(
        (count, _MOST_CORNERS, *values.shape[1:]), np.nan, dtype=_float_type(values)
    )
    for _kind, numbers, corners in _medcoupling_blocks(connectivity, index[:-1]):
        corner_values[first + in_level[numbers], : len(corners)] = values[
            offsets[numbers, None] + corners
        ]
    return corner_values


#: meshio's and meshlane's own point and cell data: the families of a MED file's points and cells
_MESHIO_OWN_DATA: Final = frozenset({"point_tags", "cell_tags"})
#: meshlane's name of a field of a MED file at a time step: its name, the step's index and time
_MED_STEP: Final = re.compile(r"(.+)\[[0-9]+\] - \S+")


def _med_component_names(field_data: Mapping[str, Any]) -> dict[str, Sequence[str]]:
    """Get the names of each MED field's components that meshlane read, by field name.

    meshlane keeps them in the order of the fields, without their names: as their units.
    """
    units, names = field_data.get("med:field_units"), field_data.get("med:nom")
    if not isinstance(units, dict) or not isinstance(names, list) or len(units) != len(names):
        return {}
    return {field: list(components) for field, components in zip(units, names)}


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


class _SourceField(NamedTuple):
    """A field of another library, its values in that library's order of points or cells."""

    #: where the field has its values
    on: FieldLocation
    #: a value or a row of values per point or cell, NaN for a cell without a value; on the
    #: corners, a row per cell of its corners' values, in the mesh's order of the corners, then
    #: NaN up to `_MOST_CORNERS`
    values: NDArray[Any]
    #: the name of each component, None for the default names
    component_names: Optional[Sequence[str]]


def _picked(
    fields: Optional[Iterable[str]], available: Sequence[str], by_default: Callable[[str], bool]
) -> list[str]:
    """Get the names of the fields to make: `fields`, or those `by_default` takes for None."""
    if fields is None:
        return [name for name in available if by_default(name)]
    if isinstance(fields, str):
        msg = f"Cannot take fields={fields!r}, a name: give a list of names, [{fields!r}]."
        raise TypeError(msg)
    names = list(fields)
    for name in names:
        if name not in available:
            found = ", ".join(map(repr, available)) or "none"
            msg = f"Cannot find the field {name!r}: the mesh's fields are {found}."
            raise ValueError(msg)
    return names


def _colorable(arrays: Iterable[Optional[ArrayLike]]) -> bool:
    """Tell whether `arrays` hold numbers, a value or a row of values per point or cell."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    shown = [np.asarray(array) for array in arrays if array is not None]
    return all(array.dtype.kind in "iuf" and array.ndim <= _TABLE for array in shown)


def _block_values(
    name: str,
    blocks: Sequence[tuple[int, int, str]],
    arrays: Sequence[Optional[ArrayLike]],
    count: int,
) -> NDArray[Any]:
    """Get the values of the field `name`, given per block, on the `count` cells of the blocks.

    Each block is the number of its first cell, its count of cells and its name. A block
    without an array, None, has cells without a value.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    given = [
        (block, np.asarray(array)) for block, array in zip(blocks, arrays) if array is not None
    ]
    for (_first, size, block_name), array in given:
        if array.dtype.kind not in "iuf":
            msg = f"Cannot make the field {name!r} of {array.dtype} values: give numbers."
            raise ValueError(msg)
        if array.ndim > _TABLE:
            msg = (
                f"Cannot make the field {name!r} of several values per cell of {block_name},"
                " such as a MED file's ELNO or ELGA field: give a value per point or cell, or"
                " read an ELNO field with MEDCoupling, which from_medcoupling takes."
            )
            raise ValueError(msg)
        if len(array) != size:
            msg = (
                f"Cannot make the field {name!r} of {len(array)} values on the {size} cells of"
                f" {block_name}."
            )
            raise ValueError(msg)
    # an empty block's array may have no columns: (0,)
    shapes = {array.shape[1:] for (_first, size, _name), array in given if size > 0}
    if len(shapes) > 1:
        msg = f"Cannot make the field {name!r} of blocks of different counts of components."
        raise ValueError(msg)
    kind = _float_type(*(array for (_first, size, _name), array in given if size > 0))
    values = np.full((count, *(shapes.pop() if shapes else ())), np.nan, dtype=kind)
    for (first, size, _name), array in given:
        if size > 0:
            values[first : first + size] = array
    return values


def _named(values: NDArray[Any], names: Optional[Sequence[str]]) -> Optional[Sequence[str]]:
    """Get `names` if they name each component of `values`, else None: the default names."""
    count = 1 if values.ndim == 1 else values.shape[1]
    return names if names is not None and len(names) == count else None


def _gathered(
    points: ArrayLike,
    parts: Iterable[_Part],
    source_count: int,
    groups: Mapping[str, Iterable[NDArray[Any]]],
    fields: Mapping[str, _SourceField],
) -> Mesh:
    """Make a mesh of the cells of another library, and of its groups and fields.

    The parts of one kind join, in their order, and a group's numbers and a cell field's
    values, those of the other library, follow its cells. A cell that no part has, such as a
    vertex, leaves its groups and its values.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    kinds: dict[CellType, list[tuple[NDArray[Any], NDArray[Any]]]] = {}
    for kind, corners, numbers in parts:
        kinds.setdefault(kind, []).append((corners, numbers))
    renumbered = np.full(source_count, -1, dtype=np.int64)
    cells: dict[CellType, NDArray[Any]] = {}
    #: the number in the other library of each of the mesh's cells, in the mesh's order
    sources: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    #: the same, per kind
    kind_sources: list[tuple[CellType, NDArray[Any]]] = []
    first = 0
    for kind, kind_parts in kinds.items():
        cells[kind] = np.concatenate([corners for corners, _numbers in kind_parts])
        numbers = np.concatenate([numbers for _corners, numbers in kind_parts])
        renumbered[numbers] = np.arange(first, first + len(numbers))
        sources.append(numbers)
        kind_sources.append((kind, numbers))
        first += len(numbers)
    mesh_groups: dict[str, NDArray[Any]] = {}
    for name, arrays in groups.items():
        numbers = renumbered[np.concatenate([np.zeros(0, dtype=np.int64), *arrays])]
        mesh_groups[name] = numbers[numbers >= 0]
    source_numbers = np.concatenate(sources)

    def values_of(field: _SourceField) -> NDArray[Any]:
        if field.on is FieldLocation.POINTS:
            return field.values
        if field.on is FieldLocation.CELLS:
            cell_values: NDArray[Any] = field.values[source_numbers]
            return cell_values
        if field.on is FieldLocation.CORNERS:
            components = field.values.shape[2:]
            return np.concatenate(
                [np.zeros((0, *components), dtype=field.values.dtype)]
                + [
                    field.values[numbers, : kind.point_count].reshape(-1, *components)
                    for kind, numbers in kind_sources
                ]
            )
        assert_never(field.on)

    mesh_fields = {
        name: MeshField(values_of(field), on=field.on, component_names=field.component_names)
        for name, field in fields.items()
    }
    return Mesh(points, cells, mesh_groups, mesh_fields)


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


def cell_dimension(kind: CellType) -> int:
    """Get 1 for a line, 2 for a flat cell and 3 for a solid one."""
    if kind is CellType.LINE:
        return 1
    if kind is CellType.TRIANGLE or kind is CellType.QUAD:
        return _PLANE
    if (
        kind is CellType.TETRA
        or kind is CellType.PYRAMID
        or kind is CellType.WEDGE
        or kind is CellType.HEXAHEDRON
    ):
        return _SPACE
    assert_never(kind)


class MeshSurface(NamedTuple):
    """The surface of some of a mesh's cells, as the web draws it: indices of its points.

    A face shared by two of the cells is inside them, and left out.
    """

    #: the points of each triangle, an array of shape (t, 3)
    triangles: NDArray[Any]
    #: the number of the cell that each triangle comes from, an array of shape (t,)
    triangle_cells: NDArray[Any]
    #: the number of the cell whose value colors each triangle first, or `triangle_cells`
    #: (see `OwnPlaces.value_cells`), an array of shape (t,)
    triangle_value_cells: NDArray[Any]
    #: how many quads there are: the last triangles are their first halves, corners 0, 1 and 2,
    #: then their second ones, corners 0, 2 and 3, in the same order
    quad_count: int
    #: the faces' edges, without the diagonals that split a quad, an array of shape (e, 2)
    edges: NDArray[Any]
    #: the line cells, an array of shape (s, 2)
    segments: NDArray[Any]
    #: the number of the cell of each segment, an array of shape (s,)
    segment_cells: NDArray[Any]


class MeshFaces(NamedTuple):
    """Faces of as many points each, of some of a mesh's cells."""

    #: the points of each face, an array of shape (f, 3) or (f, 4)
    points: NDArray[Any]
    #: the number of the cell of each face, an array of shape (f,)
    cells: NDArray[Any]
    #: whether each face is a 3D cell's, not a 2D cell itself, an array of shape (f,)
    is_solid: NDArray[Any]


class OwnPlaces(NamedTuple):
    """Which faces a view draws, so that a 2D cell and a 3D cell's face never lie together."""

    #: whether each face is drawn, an array of shape (f,)
    is_drawn: NDArray[Any]
    #: the number of the cell whose value colors each face: the 3D cell that a 2D cell lies on,
    #: else the face's own. A value that it lacks is the face's own cell's (`first_values`)
    value_cells: NDArray[Any]


def own_places(parts: Sequence[MeshFaces]) -> list[OwnPlaces]:
    """Get the faces of each of `parts` that a view draws, all of as many points.

    Two surfaces at one place would flicker: a 2D cell takes the place of the faces of 3D cells
    and of the 2D cells of the same points, the last one of the last part. The faces that 3D
    cells only have at a place are all drawn, one per part: between two parts that touch, they
    are inside, and the same cell in two parts gives each the same face.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    cells = np.concatenate([part.cells for part in parts])
    is_solid = np.concatenate([part.is_solid for part in parts])
    sizes = [len(part.cells) for part in parts]
    if is_solid.all():
        is_drawn, value_cells = np.ones(len(cells), dtype=bool), cells
    else:
        high, low = _face_keys(np.concatenate([part.points for part in parts]))
        # at each place, the 3D cells' faces, then the 2D cells, those of the last part last:
        # the sort is stable
        order = np.lexsort((~is_solid, low, high))
        high, low = high[order], low[order]
        is_first = np.ones(len(order), dtype=bool)
        is_first[1:] = (high[1:] != high[:-1]) | (low[1:] != low[:-1])
        firsts = np.flatnonzero(is_first)
        counts = np.diff(np.append(firsts, len(order)))
        lasts = firsts + counts - 1
        sorted_solid, sorted_cells = is_solid[order], cells[order]
        is_drawn = np.empty(len(order), dtype=bool)
        is_drawn[order] = np.where(
            sorted_solid,
            np.repeat(sorted_solid[lasts], counts),
            np.arange(len(order)) == np.repeat(lasts, counts),
        )
        value_cells = np.empty(len(order), dtype=cells.dtype)
        # the first one's where it is a 3D cell, else each one's own
        first_is_solid = np.repeat(sorted_solid[firsts], counts)
        value_cells[order] = np.where(
            first_is_solid & ~sorted_solid, np.repeat(sorted_cells[firsts], counts), sorted_cells
        )
    ends = np.cumsum(sizes)[:-1]
    return [
        OwnPlaces(drawn, numbers)
        for drawn, numbers in zip(np.split(is_drawn, ends), np.split(value_cells, ends))
    ]


def first_values(values: NDArray[Any], first: NDArray[Any], second: NDArray[Any]) -> NDArray[Any]:
    """Get the values at the indices `first`, those at `second` where they are NaN."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    found: NDArray[Any] = values[first]
    if second is not first:
        is_missing = np.isnan(found)
        found[is_missing] = values[second[is_missing]]
    return found


def has_same_cells(mesh: Mesh, other: Mesh) -> bool:
    """Tell whether two meshes differ by their fields alone, as the steps of a computation do.

    Their surfaces are then the same. Comparing the arrays takes a tenth of the time of the
    digest, which a mesh made by `Mesh(...)` makes again.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    return mesh is other or (
        np.array_equal(mesh.points, other.points)
        and all(
            # the cells are numbered in the order of their kinds
            list(arrays) == list(others)
            and all(map(np.array_equal, arrays.values(), others.values()))
            for arrays, others in ((mesh.cells, other.cells), (mesh.groups, other.groups))
        )
    )


def cells_outside(mesh: Mesh, names: Iterable[str]) -> NDArray[Any]:
    """Get the sorted numbers of the cells of `mesh` in none of its groups `names`."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    is_outside = np.ones(mesh.cell_count, dtype=bool)
    is_outside[mesh.group_cells(names)] = False
    return np.flatnonzero(is_outside)


def _sorted_once(numbers: NDArray[Any]) -> NDArray[Any]:
    """Get the numbers sorted, each one once, as `np.unique` does.

    From NumPy 2.3 on, `np.unique` finds them with a hash table, which takes several times longer.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    ordered: NDArray[Any] = np.sort(numbers)
    is_first = np.ones(len(ordered), dtype=bool)
    is_first[1:] = ordered[1:] != ordered[:-1]
    kept: NDArray[Any] = ordered[is_first]
    return kept


class PartFaces(NamedTuple):
    """The faces drawn of some of a mesh's cells, and its line cells, as indices of its points."""

    #: the faces of 3 points, then those of 4, each with which of them are drawn
    faces: list[tuple[MeshFaces, OwnPlaces]]
    #: the line cells, an array of shape (s, 2)
    segments: NDArray[Any]
    #: the number of the cell of each segment, an array of shape (s,)
    segment_cells: NDArray[Any]


def mesh_faces(mesh: Mesh, parts: Sequence[ArrayLike]) -> list[PartFaces]:
    """Get the faces of `parts`, the numbers of some cells of `mesh` each.

    A 3D cell gives its faces that no other cell of its part shares, a 2D cell itself, and a
    line cell a segment. A 2D cell takes the place of the faces that it lies on, in any part
    (`own_places`).
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    chosen = [np.asarray(numbers, dtype=np.int64).reshape(-1) for numbers in parts]
    part_faces = [_part_faces(mesh, numbers) for numbers in chosen]
    places = [own_places([faces[size] for faces in part_faces]) for size in _FACE_SIZES]
    return [
        PartFaces(
            [(faces[size], own[index]) for size, own in zip(_FACE_SIZES, places)],
            *_segments(mesh, numbers),
        )
        for index, (numbers, faces) in enumerate(zip(chosen, part_faces))
    ]


def mesh_surfaces(mesh: Mesh, parts: Sequence[ArrayLike]) -> list[MeshSurface]:
    """Get the faces of `parts` (`mesh_faces`) as triangles, with their edges."""
    return [_triangulated(*part) for part in mesh_faces(mesh, parts)]


#: how many points a face has: a triangle or a quad
_FACE_SIZES: Final = (3, 4)


def _part_faces(mesh: Mesh, chosen: NDArray[Any]) -> dict[int, MeshFaces]:
    """Get the faces of the cells `chosen`, by their count of points: one that two share is out."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    flat: dict[int, tuple[NDArray[Any], NDArray[Any]]] = {
        size: (np.zeros((0, size), dtype=np.uint32), np.zeros(0, dtype=np.int64))
        for size in _FACE_SIZES
    }
    solid: dict[int, list[tuple[NDArray[Any], NDArray[Any]]]] = {size: [] for size in _FACE_SIZES}
    for kind, cells, cell_numbers in _chosen_cells(mesh, chosen):
        dimension = cell_dimension(kind)
        if dimension == _PLANE:
            flat[kind.point_count] = (cells, cell_numbers)
        elif dimension == _SPACE:
            for face in _FACES[kind]:
                solid[len(face)].append((cells[:, face], cell_numbers))
    faces: dict[int, MeshFaces] = {}
    for size, (points, numbers) in flat.items():
        faces[size] = MeshFaces(points, numbers, np.zeros(len(numbers), dtype=bool))
        if len(solid[size]) > 0:
            outer, outer_numbers = _outer_faces(solid[size])
            faces[size] = MeshFaces(
                np.concatenate([points, outer]),
                np.concatenate([numbers, outer_numbers]),
                np.repeat([False, True], [len(numbers), len(outer_numbers)]),
            )
    return faces


def _chosen_cells(
    mesh: Mesh, chosen: NDArray[Any]
) -> Iterator[tuple[CellType, NDArray[Any], NDArray[Any]]]:
    """Get the points and the numbers of the cells `chosen`, kind by kind."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    first = 0
    for kind, indices in mesh.cells.items():
        cell_numbers = chosen[(chosen >= first) & (chosen < first + len(indices))]
        # half the memory of int64: a mesh of 2**32 points would take 100 GB
        yield kind, indices[cell_numbers - first].astype(np.uint32), cell_numbers
        first += len(indices)


def _segments(mesh: Mesh, chosen: NDArray[Any]) -> tuple[NDArray[Any], NDArray[Any]]:
    """Get the points and the numbers of the line cells among `chosen`."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    first = 0
    for kind, indices in mesh.cells.items():
        if kind is CellType.LINE:  # the others aren't read: a solid mesh has none
            cell_numbers = chosen[(chosen >= first) & (chosen < first + len(indices))]
            return indices[cell_numbers - first], cell_numbers
        first += len(indices)
    return np.zeros((0, 2), dtype=np.int64), np.zeros(0, dtype=np.int64)


def _triangulated(
    faces: Iterable[tuple[MeshFaces, OwnPlaces]],
    segments: NDArray[Any],
    segment_cells: NDArray[Any],
) -> MeshSurface:
    """Get the surface of the faces drawn of one part, as triangles and edges."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    triangles: list[NDArray[Any]] = [np.zeros((0, 3), dtype=np.uint32)]
    triangle_cells: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    value_cells: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    edges: list[NDArray[Any]] = [np.zeros(0, dtype=np.uint64)]
    quad_count = 0
    for (all_points, all_cells, _is_solid), own in faces:
        points, cell_numbers = all_points[own.is_drawn], all_cells[own.is_drawn]
        values = own.value_cells[own.is_drawn]
        size = points.shape[1]
        if size == max(_FACE_SIZES):
            quad_count = len(points)
        # a quad as two triangles that share its diagonal 0-2
        for corners in ((0, 1, 2), (0, 2, 3))[: size - 2]:
            triangles.append(points[:, corners])
            triangle_cells.append(cell_numbers)
            value_cells.append(values)
        edges.extend(
            _pair_keys(points[:, corner], points[:, (corner + 1) % size]) for corner in range(size)
        )
    keys = _sorted_once(np.concatenate(edges))
    numbers, value_numbers = np.concatenate(triangle_cells), np.concatenate(value_cells)
    return MeshSurface(
        triangles=np.concatenate(triangles).astype(np.int64),
        triangle_cells=numbers,
        # one array for both where no 2D cell lies on a 3D one: a renderer keeps them
        triangle_value_cells=numbers if np.array_equal(numbers, value_numbers) else value_numbers,
        quad_count=quad_count,
        edges=np.column_stack([keys >> _INDEX_BITS, keys & (2**_INDEX_BITS - 1)]).astype(np.int64),
        segments=segments,
        segment_cells=segment_cells,
    )


def has_point(mesh: Mesh, cell: int, point: int) -> bool:
    """Tell whether `point` is one of the points of `cell`."""
    first = 0
    for indices in mesh.cells.values():
        local = cell - first
        if 0 <= local < len(indices) and (indices[local] == point).any():
            return True
        first += len(indices)
    return False


def corner_numbers(mesh: Mesh, cells: ArrayLike, points: ArrayLike) -> NDArray[Any]:
    """Get the number of the corner of each of `cells` at its point of `points`.

    The corners are numbered as the rows of a field on `FieldLocation.CORNERS`: a cell's
    corners after those of the cells before it. Each point is one of its cell's points: a
    backend draws each face with the values of its own cell's corners. A cell that holds its
    point twice gives the first corner there.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    cell_numbers = np.asarray(cells, dtype=np.int64).reshape(-1)
    point_numbers = np.asarray(points, dtype=np.int64).reshape(-1)
    corners = np.zeros(len(cell_numbers), dtype=np.int64)
    first_cell = first_corner = 0
    for kind, indices in mesh.cells.items():
        size = kind.point_count
        inside = (cell_numbers >= first_cell) & (cell_numbers < first_cell + len(indices))
        local = cell_numbers[inside] - first_cell
        point = point_numbers[inside]
        # the place of the point among its cell's points, a place at a time: a table of each
        # cell's points would take 8 times the memory of the corners. The last one set wins,
        # so a point held twice takes its first place
        place = np.zeros(len(local), dtype=np.int64)
        for corner in range(size - 1, -1, -1):
            place[indices[local, corner] == point] = corner
        corners[inside] = first_corner + local * size + place
        first_cell += len(indices)
        first_corner += len(indices) * size
    return corners


def _pair_keys(first: NDArray[Any], second: NDArray[Any]) -> NDArray[Any]:
    """Get a key per pair of points, the same in either order."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    return _ordered_keys(np.minimum(first, second), np.maximum(first, second))


def _ordered_keys(low: NDArray[Any], high: NDArray[Any]) -> NDArray[Any]:
    """Get a key per pair of points, the lower one first."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    keys: NDArray[Any] = low.astype(np.uint64)
    keys <<= np.uint64(_INDEX_BITS)
    keys |= high.astype(np.uint64)
    return keys


def _face_keys(points: NDArray[Any]) -> tuple[NDArray[Any], NDArray[Any]]:
    """Get two keys per face, both equal only for faces of the same points, in any order."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    # each face's points in order, by columns: np.sort on the rows takes several times longer
    first, second, third = (np.ascontiguousarray(points[:, corner]) for corner in range(3))
    first, second = np.minimum(first, second), np.maximum(first, second)
    if points.shape[1] > _PLANE + 1:
        fourth = np.ascontiguousarray(points[:, 3])
        third, fourth = np.minimum(third, fourth), np.maximum(third, fourth)
        first, third = np.minimum(first, third), np.maximum(first, third)
        second, fourth = np.minimum(second, fourth), np.maximum(second, fourth)
        return _ordered_keys(first, np.minimum(second, third)), _ordered_keys(
            np.maximum(second, third), fourth
        )
    second, third = np.minimum(second, third), np.maximum(second, third)
    first, second = np.minimum(first, second), np.maximum(first, second)
    return _ordered_keys(first, second), third


def _outer_faces(
    parts: list[tuple[NDArray[Any], NDArray[Any]]],
) -> tuple[NDArray[Any], NDArray[Any]]:
    """Get the faces of one size that one cell only has, and their cells' numbers."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    points = np.concatenate([face for face, _numbers in parts])
    cell_numbers = np.concatenate([numbers for _face, numbers in parts])
    kept = _lone_faces(*_face_keys(points))
    return points[kept], cell_numbers[kept]


def _lone_faces(high: NDArray[Any], low: NDArray[Any]) -> NDArray[Any]:
    """Get the sorted numbers of the faces that no other one equals, by their `_face_keys`.

    A sort of one number per face, a mix of its keys then its own number, puts equal faces side
    by side, in a fraction of the time that sorting by both keys takes for a mesh numbered in no
    order. The mix only brings them together: the keys themselves tell whether two are equal, and
    the few faces beside different ones of the same mix are sorted by their keys. The result is
    exact, whatever the mix.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    count = len(high)
    if count == 0:
        return np.zeros(0, dtype=np.int64)
    bits = np.uint64(count.bit_length())
    values = _face_mix(high, low) >> bits << bits
    values |= np.arange(count, dtype=np.uint64)
    values.sort()
    order = (values & ((np.uint64(1) << bits) - np.uint64(1))).astype(np.int64)
    values >>= bits
    has_same_mix = values[1:] == values[:-1]
    is_equal = _equals_next(high, low, order)
    is_lone = _has_no_equal(is_equal)
    is_mixed_up = has_same_mix & ~is_equal
    if is_mixed_up.any():
        # different faces of the same mix: equal ones may be apart among them
        runs = np.concatenate([[0], np.cumsum(~has_same_mix)])
        is_unsure = np.zeros(runs[-1] + 1, dtype=bool)
        is_unsure[runs[1:][is_mixed_up]] = True
        places = np.flatnonzero(is_unsure[runs])
        faces = order[places]
        by_keys = np.lexsort((low[faces], high[faces]))
        is_lone[places[by_keys]] = _has_no_equal(_equals_next(high, low, faces[by_keys]))
    return np.sort(order[is_lone])


def _face_mix(high: NDArray[Any], low: NDArray[Any]) -> NDArray[Any]:
    """Get a number of 64 bits per face, equal for equal keys, its first bits spread out."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    # a product spreads a number over the bits above its own: shifted, then mixed again
    mixed: NDArray[Any] = high * np.uint64(0x9E3779B97F4A7C15)
    mixed ^= mixed >> np.uint64(32)
    mixed += low
    mixed *= np.uint64(0xC2B2AE3D27D4EB4F)
    return mixed


def _equals_next(high: NDArray[Any], low: NDArray[Any], order: NDArray[Any]) -> NDArray[Any]:
    """Tell whether each face in `order`, but the last one, has the keys of the next one."""
    sorted_high, sorted_low = high[order], low[order]
    is_equal: NDArray[Any] = (sorted_high[1:] == sorted_high[:-1]) & (
        sorted_low[1:] == sorted_low[:-1]
    )
    return is_equal


def _has_no_equal(is_equal: NDArray[Any]) -> NDArray[Any]:
    """Tell whether each element equals neither neighbour, as `_equals_next` compares them."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    is_lone = np.ones(len(is_equal) + 1, dtype=bool)
    is_lone[1:] &= ~is_equal
    is_lone[:-1] &= ~is_equal
    return is_lone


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
        _check_up(_difference(self.focal_point, self.position), self.view_up)

    def side(self) -> CameraSide:
        """Get the side that the camera looks from, to fit the cells drawn from it again."""
        return CameraSide(
            direction=_difference(self.position, self.focal_point), view_up=self.view_up
        )


def _check_up(sight: tuple[float, float, float], up: tuple[float, float, float]) -> None:
    """Refuse a camera's direction up on screen that is zero or along the line it looks on."""
    if up == (0.0, 0.0, 0.0):
        msg = "Cannot set a camera's view_up to (0, 0, 0): give a direction."
        raise ValueError(msg)
    # parallel: no direction is up on screen, and VTK draws nothing. Scaled, the products of
    # numbers near the largest float stay finite
    sight, scaled_up = _scaled(sight), _scaled(up)
    if math.hypot(*_cross(sight, scaled_up)) <= (
        _PARALLEL * math.hypot(*sight) * math.hypot(*scaled_up)
    ):
        msg = (
            f"Cannot set a camera's view_up to {up}, along the line it looks on: give a"
            " direction across it."
        )
        raise ValueError(msg)


#: the sine of the angle between two directions below which they are parallel
_PARALLEL = 1e-6


def _direction(value: Iterable[float]) -> tuple[float, float, float]:
    """Get `value` at length 1; a vector of infinite or NaN numbers is left to the validator."""
    vector = _vector(value)
    if not all(math.isfinite(component) for component in vector):
        return vector
    if vector == (0.0, 0.0, 0.0):
        msg = "Cannot set a camera's direction to (0, 0, 0): give a direction."
        raise ValueError(msg)
    return _unit(_scaled(vector))


def _difference(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    """Get a direction from `b` to `a`, halved when the numbers are too large to subtract."""
    x, y, z = (a_i - b_i for a_i, b_i in zip(a, b))
    if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
        return x, y, z
    return a[0] / 2 - b[0] / 2, a[1] / 2 - b[1] / 2, a[2] / 2 - b[2] / 2


def _scaled(a: tuple[float, float, float]) -> tuple[float, float, float]:
    """Get the nonzero, finite `a` over its largest component: its length is then finite."""
    largest = max(abs(a[0]), abs(a[1]), abs(a[2]))
    return a[0] / largest, a[1] / largest, a[2] / largest


@attrs.frozen(kw_only=True)
class CameraSide:
    """A side from which a mesh view's camera fits the cells that it draws, at the view's size.

    `MeshCamera.side` gives the side of a camera that the user moved.
    """

    #: from the center of the cells drawn to the camera; of length 1 once set
    direction: tuple[float, float, float] = attrs.field(
        converter=_direction, validator=_check_vector
    )
    #: the direction that points up on screen
    view_up: tuple[float, float, float] = attrs.field(
        default=(0.0, 0.0, 1.0), converter=_vector, validator=_check_vector
    )

    def __attrs_post_init__(self) -> None:
        _check_up(self.direction, self.view_up)


class CameraPreset(enum.Enum):
    """A side from which a mesh view's camera sees the whole mesh."""

    #: from -y, +z up
    FRONT = "front"
    #: from +y, +z up
    BACK = "back"
    #: from -x, +z up
    LEFT = "left"
    #: from +x, +z up
    RIGHT = "right"
    #: from +z, +y up
    TOP = "top"
    #: from -z, +y up
    BOTTOM = "bottom"
    #: from the side of +x, -y and +z, +z up
    ISO = "iso"


_SIDE = 1 / math.sqrt(3)


def _preset_side(preset: CameraPreset) -> CameraSide:
    """Get the side that `preset` names."""
    z_up, y_up = (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)
    if preset is CameraPreset.FRONT:
        direction, view_up = (0.0, -1.0, 0.0), z_up
    elif preset is CameraPreset.BACK:
        direction, view_up = (0.0, 1.0, 0.0), z_up
    elif preset is CameraPreset.LEFT:
        direction, view_up = (-1.0, 0.0, 0.0), z_up
    elif preset is CameraPreset.RIGHT:
        direction, view_up = (1.0, 0.0, 0.0), z_up
    elif preset is CameraPreset.TOP:
        direction, view_up = (0.0, 0.0, 1.0), y_up
    elif preset is CameraPreset.BOTTOM:
        direction, view_up = (0.0, 0.0, -1.0), y_up
    elif preset is CameraPreset.ISO:
        direction, view_up = (_SIDE, -_SIDE, _SIDE), z_up
    else:
        assert_never(preset)
    return CameraSide(direction=direction, view_up=view_up)


@attrs.frozen
class MeshPick:
    """What of a mesh the user clicked, which `MeshView.clicked` emits.

    The numbers are the indices of `Mesh`, from 0: a cell's counts the cells of the kinds before
    its own in `Mesh.cells`, as in a group or in a field on the cells. A solver's file can number
    them in another way.
    """

    #: the cell clicked, also for a click on a face of a 3D cell; where a 2D cell lies on the
    #: face, the 2D cell
    cell: int
    #: the point nearest to the click, among those of the face or of the line clicked
    point: int
    #: the shown group whose color the place clicked has; None for a cell in none of them, or
    #: while the view shows no groups
    group: Optional[str]
    #: every group of the mesh that has the cell, in the order of `Mesh.groups`
    groups: tuple[str, ...]


def mesh_pick(mesh: Mesh, cell: int, point: int, group: Optional[str]) -> MeshPick:
    """Get what the user clicked, with the groups that have the cell."""
    groups = tuple(name for name, numbers in mesh.groups.items() if (numbers == cell).any())
    return MeshPick(cell, point, group, groups)


#: the text of a mesh view at the pointer, by what it's for: the number of the cell and of the
#: point, the field's value, and the value that a 2D cell takes from the 3D cell under it
MESH_HOVER_TEXTS: Mapping[str, str] = {
    "cell": T("Cell: {number}"),
    "point": T("Point: {number}"),
    "value": T("{field}: {value}"),
    "value_of_cell": T("{field}: {value} (cell {number})"),
}


def _placeholders(text: str) -> set[str]:
    """Get the names of the values that a text at the mouse writes."""
    return {name for _, name, _, _ in Formatter().parse(text) if name is not None}


#: the formats of an `int` that write all its decimal digits: not "1.6e+05" for 159123, nor "10"
#: for 16. Without digits that it doesn't have, such as "120" with the fill of "{:0<3}", and 99
#: wide at most: a width of a million takes the memory
_WHOLE_NUMBER = re.compile(
    r"(?:(?:[^\d{}]?[<>^=])?[-+ ]?(?:[1-9][0-9]?)?|[-+ ]?0[0-9]{0,2})(?:[,_]?d?|n)"
)


def _writes_in_full(placeholder: str, spec: str) -> bool:
    """Tell whether a text at the mouse shows all of a value written with the format `spec`."""
    if placeholder != "number":
        return spec == ""  # already a text, which "{value:.3}" cuts: "123" for 1234.5
    return _WHOLE_NUMBER.fullmatch(spec) is not None


def _try_hover_text(name: str, text: str) -> None:
    """Raise `ValueError` for a text at the mouse that can't be written, or not in full."""
    example = MESH_HOVER_TEXTS[name]
    try:
        for _, placeholder, spec, conversion in Formatter().parse(text):
            # e.g. "{0}", "{cell}", "{number.foo}", "{number!r}"
            if placeholder is not None and (
                placeholder not in _placeholders(example)
                or conversion
                or not _writes_in_full(placeholder, spec or "")
            ):
                raise ValueError(text)  # noqa: TRY301 (with the message of the other mistakes)
    # e.g. "{", "{number:s}", a text that isn't one
    except (ValueError, TypeError) as error:
        msg = f"Cannot write the text {name!r} at the mouse as {text!r}: see {example!r}."
        raise ValueError(msg) from error


def _hover_text(name: str, text: str) -> str:
    """Get the text to write: `text`, or as in the code for a translation with a mistake.

    One that can't be written, or that doesn't have the same values. A catalog's mistake must not
    stop a change of language halfway. Raises `ValueError` for a text that the code gives so.
    """
    if not isinstance(text, TranslatedText):
        _try_hover_text(name, text)
        return text
    written = text.translated(no_translation)  # with the values that the code gave it
    _try_hover_text(name, written)
    try:
        _try_hover_text(name, text)
    except ValueError:
        return written
    return text if _placeholders(text) == _placeholders(written) else written


def _check_hover_texts(
    _instance: Any, _attribute: attrs.Attribute[Any], texts: Mapping[str, str]
) -> None:
    for name, text in texts.items():
        if name not in MESH_HOVER_TEXTS:
            names = ", ".join(MESH_HOVER_TEXTS)
            msg = f"A mesh view has no text {name!r} at the mouse: give one of {names}."
            raise ValueError(msg)
        shown = _hover_text(name, text)
        if shown != text:
            msg = "Cannot write the text %r at the mouse as its translation %r: it shows as %r."
            LOGGER.warning(msg, name, text, shown)


class MeshSpot(NamedTuple):
    """A place of a mesh's image: a cell, and its point nearest to the place."""

    cell: int
    #: the cell whose value shows there first (`MeshSurface.triangle_value_cells`)
    value_cell: int
    point: int


class MeshHoverText(NamedTuple):
    """What a mesh view writes of a place of its image: the values of its fields, by name.

    A renderer takes them at once, then makes the text of a place, also in another thread.
    """

    mesh: Mesh
    field: Optional[str]
    component: Optional[int]
    magnitude_text: str
    texts: Mapping[str, str]

    def at(self, spot: MeshSpot) -> str:
        """Get the lines of the text at `spot`: a text that `texts` lacks has none."""
        lines = [
            self._write("cell", number=spot.cell),
            self._write("point", number=spot.point),
            self._value(spot),
        ]
        return "\n".join(line for line in lines if line != "")

    def _write(self, name: str, **values: Any) -> str:
        if name not in self.texts:
            return ""
        # a plain text's `format`: a text that `join_text` joined refuses its own
        return str.format(_hover_text(name, self.texts[name]), **values)

    def _value(self, spot: MeshSpot) -> str:
        field = None if self.field is None else self.mesh.fields.get(self.field)
        if self.field is None or field is None:
            return ""
        cell = spot.cell
        value = _value_at(self.mesh, field, self.component, spot.value_cell, spot.point)
        if value is None:
            return ""
        if value == value:  # noqa: PLR0124 (not NaN, of any type)
            cell = spot.value_cell
        else:  # no value there: the cell's own, as the colors do
            value = _value_at(self.mesh, field, self.component, spot.cell, spot.point)
        is_own = cell == spot.cell or field.on is FieldLocation.POINTS
        return self._write(
            "value" if is_own else "value_of_cell",
            field=_field_title(field, self.field, self.component, self.magnitude_text),
            value=_exact_text(value),
            number=cell,
        )


def _value_at(
    mesh: Mesh, field: MeshField, component: Optional[int], cell: int, point: int
) -> Optional[Any]:
    """Get the value that a field has in `cell`, at `point`; None without this component."""
    if field.on is FieldLocation.POINTS:
        row = point
    elif field.on is FieldLocation.CELLS:
        row = cell
    elif field.on is FieldLocation.CORNERS:
        row = int(corner_numbers(mesh, [cell], [point])[0])
    else:
        assert_never(field.on)
    values = _component(field.values[row : row + 1].reshape(1, -1), component)
    return None if values is None else values[0]


def _exact_text(value: Any) -> str:
    """Write a NumPy float with the fewest digits that tell it from any other; "-" for NaN.

    Those of its own type: a float32 0.1 is "0.1", not the "0.10000000149011612" of its float64.
    """
    if value != value:  # noqa: PLR0124 (NaN, of any type)
        return "-"
    text = str(value)
    return text.removesuffix(".0")


class OtherCells(enum.Enum):
    """How a mesh view draws the cells in none of its shown groups."""

    #: left out: the groups alone
    HIDDEN = "hidden"
    #: in grey that the groups show through, inside the part too
    TRANSPARENT = "transparent"
    #: in grey, opaque: the groups on the part's surface
    SHOWN = "shown"


#: the colors of a field's lookup table on each backend
MESH_TABLE_COLORS: Final = 256
#: how far a value on the edge of a color band goes into the band above, over the scale
_BAND_EDGE = 1e-5
#: the most entries of the table once each band's color is repeated: a GPU rounds a place on the
#: table to about 1/256 of an entry, which must stay under `_BAND_EDGE`
MESH_BAND_ENTRIES: Final = 4080
#: the angle that a 3D view's camera sees, top to bottom, in degrees: VTK's own
MESH_VIEW_ANGLE = 30.0
#: how each backend draws a mesh view: the width of a line cell on screen, in pixels; the
#: default color of the cells' edges; the grey of the cells in none of the shown groups, on a light
#: and on a dark background, and their opacity when transparent, which the groups show through
MESH_LINE_WIDTH: Final = 2.0
MESH_EDGE_COLOR: Final = "#404040"
MESH_OTHER_GREY: Final = {False: "#a0a0a0", True: "#707070"}
MESH_OTHER_OPACITY: Final = 0.2
#: the light of a mesh view: the share of each color that every face shows, and where its one
#: lamp stands, as VTK's camera light places it: up and left of the camera, looking at what the
#: camera looks at. The faces facing the lamp show their color as it is, the others darker, by
#: as much as they turn away: each side of a box in its own shade, none black
MESH_AMBIENT: Final = 0.4
MESH_LIGHT_POSITION: Final = (-0.4, 0.6, 1.0)
#: the colors of the x, y and z axes that a mesh view shows in its corner, light enough for
#: VTK's black letters
MESH_AXIS_COLORS: Final = ("#f87171", "#4ade80", "#60a5fa")
#: how far the pointer goes, in pixels, before a press on the mesh is a drag, which moves the
#: camera: below, a hand's tremble in a click (`DRAG_DISTANCE` in `scenes.js`)
MESH_DRAG_DISTANCE: Final = 3
#: how long the pointer rests on the mesh before the text of the place shows, in seconds, and how
#: far from the pointer the text is, in pixels (`REST_DELAY` and `HOVER_GAP` in `scenes.js`)
MESH_REST_DELAY: Final = 0.15
MESH_HOVER_GAP: Final = 12
#: how far from a line cell the pointer still picks it, in pixels (`LINE_REACH` in `meshes.js`)
MESH_LINE_REACH: Final = 4
#: how near two depths are at the same place, as a share of the depth: 32-bit points round
#: (`SAME_DEPTH` in `meshes.js`)
MESH_SAME_DEPTH: Final = 1e-5
#: how much a face slants at most where a line on it is picked beside the line itself, as the
#: depth that it goes for a pixel's size on the screen (`LINE_SLANT` in `meshes.js`)
MESH_LINE_SLANT: Final = 10


class FieldColoring(NamedTuple):
    """How a mesh view colors its cells by a field, as each backend draws it."""

    #: where the field has its values, a position each
    on: FieldLocation
    #: each point's or cell's place on the color scale, from 0 to 1; NaN: no value, in grey
    positions: NDArray[Any]
    #: the legend's title, e.g. "Displacement (X)"; empty for a field the mesh doesn't have
    title: str
    #: the values of the scale's ends; None for a field without values
    low: Optional[float]
    high: Optional[float]


def field_coloring(  # noqa: PLR0913 (the view's fields that the coloring is made of)
    mesh: Optional[Mesh],
    name: Optional[str],
    component: Optional[int],
    field_range: Optional[tuple[float, float]],
    scale: ColorScale,
    magnitude_text: str = "Magnitude",
) -> Optional[FieldColoring]:
    """Get how a mesh view colors `mesh` by its field `name`; None for its groups' colors.

    The colors range over `field_range`, or over the values of the component shown, a scale's
    own `low` and `high` first. A field or component that the mesh doesn't have gives every
    cell no value. Take the values separately, as a renderer refreshes one before the view
    holds it.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    if mesh is None or name is None:
        return None
    field = mesh.fields.get(name)
    values = None if field is None else field.component_values(component)
    if field is None or values is None:
        return FieldColoring(FieldLocation.CELLS, np.full(mesh.cell_count, np.nan), "", None, None)
    title = _field_title(field, name, component, magnitude_text)
    low, high = field_range if field_range is not None else _value_range(values)
    try:
        low, high = scale.range(scale.usable_low(low, values), high)
    except ValueError:  # no values, or a scale's own end past the other one
        return FieldColoring(field.on, np.full(len(values), np.nan), title, None, None)
    positions = scale.positions_of(values, low=low, high=high)
    if scale.bands is not None:
        # a value on the edge of a band is in the band above, also once a backend rounds its
        # place; NaN stays NaN
        positions = np.minimum(positions + _BAND_EDGE, 1.0)
    return FieldColoring(field.on, positions, title, low, high)


def mesh_table(scale: ColorScale) -> list[str]:
    """Get the lookup table that a backend maps a field's positions through, from 0 to 1.

    A color per band for a scale with `ColorScale.bands`: their edges are then exact.
    """
    return scale.table(MESH_TABLE_COLORS if scale.bands is None else scale.bands)


def _field_title(field: MeshField, name: str, component: Optional[int], magnitude_text: str) -> str:
    """Get the legend's title of a field's `component`, one that the field has."""
    if field.component_count == 1:
        return name
    shown = magnitude_text if component is None else field.component_names[component]
    return f"{name} ({shown})"


def position_inputs(scale: ColorScale) -> tuple[Any, ...]:
    """Get what the positions of a field's values on `scale` come from, not its colors."""
    return (scale.low, scale.high, scale.middle, scale.spacing, scale.bands is not None)


class FieldColorings:
    """The last field coloring that `field_coloring` made, kept at its inputs.

    A large mesh's takes a while to make again, and a renderer asks at each refresh. A change of
    the scale's colors, or of the magnitude's text, keeps the same array of positions: a
    backend then changes only its colors or its legend.
    """

    def __init__(self) -> None:
        self._kept: Optional[
            tuple[Optional[Mesh], tuple[Any, ...], str, Optional[FieldColoring]]
        ] = None

    def coloring(  # noqa: PLR0913 (those of `field_coloring`)
        self,
        mesh: Optional[Mesh],
        name: Optional[str],
        component: Optional[int],
        field_range: Optional[tuple[float, float]],
        scale: ColorScale,
        magnitude_text: str,
    ) -> Optional[FieldColoring]:
        """Get `field_coloring` of these values, the one kept if they didn't change."""
        # what the positions are made of, not the scale's colors
        inputs = (name, component, field_range, position_inputs(scale))
        kept = self._kept
        # the mesh by identity: a mesh has no equality
        if kept is None or kept[0] is not mesh or kept[1] != inputs:
            coloring = field_coloring(mesh, name, component, field_range, scale, magnitude_text)
        else:
            coloring = kept[3]
            if kept[2] != magnitude_text and coloring is not None and coloring.title != "":
                assert mesh is not None  # a coloring has a mesh
                assert name is not None  # and a field's name
                title = _field_title(mesh.fields[name], name, component, magnitude_text)
                coloring = coloring._replace(title=title)
        self._kept = (mesh, inputs, magnitude_text, coloring)
        return coloring


def _value_range(values: NDArray[Any]) -> tuple[Optional[float], Optional[float]]:
    """Get the lowest and the highest of `values` but NaN; None, None if all are NaN."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    numbers = values[~np.isnan(values)]
    if len(numbers) == 0:
        return None, None
    return float(numbers.min()), float(numbers.max())


def mesh_displacement(mesh: Optional[Mesh], name: Optional[str]) -> Optional[NDArray[Any]]:
    """Get how far the field `name` moves each point of `mesh`, of shape (n, 3); None for none.

    None without a mesh or a name, and for a field that the mesh doesn't have, a field on its
    cells or their corners, or one of other than 2 or 3 components: a mesh view then draws the
    points where they are. A field of 2 components moves the points in x and y. A point without
    a value stays.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    field = None if mesh is None or name is None else mesh.fields.get(name)
    if (
        field is None
        or field.on is not FieldLocation.POINTS
        or field.component_count not in (_PLANE, _SPACE)
    ):
        return None
    values = field.values
    # the field's own read-only array when it can: a session's renderer keeps what it gets
    if np.isnan(values).any():
        values = _read_only(np.nan_to_num(values, nan=0.0))
    if field.component_count == _PLANE:
        values = _read_only(np.column_stack([values, np.zeros(len(values), dtype=values.dtype)]))
    return values


class MeshMove(NamedTuple):
    """How a deformation moves the points of a mesh, and what of them a camera then fits."""

    #: what `mesh_displacement` gives
    displacement: NDArray[Any]
    #: what the displacement is multiplied by
    scale: float
    #: the points before the move too, for a view that draws them
    fits_undeformed: bool = False


class MeshDisplacements:
    """The last displacement that `mesh_displacement` made, kept at its mesh and field's name.

    A large mesh's takes a while to make again, and a renderer asks at each change of the
    deformation's scale.
    """

    def __init__(self) -> None:
        self._kept: Optional[tuple[Optional[Mesh], Optional[str], Optional[NDArray[Any]]]] = None

    def displacement(self, mesh: Optional[Mesh], name: Optional[str]) -> Optional[NDArray[Any]]:
        """Get `mesh_displacement` of `mesh` and `name`, the one kept if they didn't change."""
        kept = self._kept
        # the mesh by identity: a mesh has no equality
        if kept is None or kept[0] is not mesh or kept[1] != name:
            kept = self._kept = (mesh, name, mesh_displacement(mesh, name))
        return kept[2]

    def move(
        self, mesh: Optional[Mesh], name: Optional[str], scale: float, *, fits_undeformed: bool
    ) -> Optional[MeshMove]:
        """Get how the field `name` times `scale` moves `mesh`; None without a displacement."""
        displacement = self.displacement(mesh, name)
        return None if displacement is None else MeshMove(displacement, scale, fits_undeformed)


def _field_range(value: Optional[Iterable[float]]) -> Optional[tuple[float, float]]:
    if value is None:
        return None
    low, high = (float(end) for end in value)
    return low, high


def _check_field_range(
    _instance: Any, _attribute: attrs.Attribute[Any], value: Optional[tuple[float, float]]
) -> None:
    if value is not None and not (
        math.isfinite(value[0]) and math.isfinite(value[1]) and value[0] <= value[1]
    ):
        msg = f"Cannot color a field from {value[0]} to {value[1]}: give finite low <= high."
        raise ValueError(msg)


def _check_deformation_scale(
    _instance: Any, _attribute: attrs.Attribute[Any], value: float
) -> None:
    if not math.isfinite(value):
        msg = f"Cannot scale a mesh's deformation by {value}: give a finite number."
        raise ValueError(msg)


def _check_edge_width(_instance: Any, _attribute: attrs.Attribute[Any], value: float) -> None:
    if not (math.isfinite(value) and value > 0):
        msg = f"Cannot draw a mesh's edges {value} pixels wide: give a positive width."
        raise ValueError(msg)


def _check_edge_color(_instance: Any, _attribute: attrs.Attribute[Any], value: str) -> None:
    if _COLOR_PATTERN.fullmatch(value) is None:
        msg = f"Cannot color a mesh's edges {value!r}: give the color as #rrggbb."
        raise ValueError(msg)


@attrs.frozen
class UndeformedEdges:
    """The edges of a mesh before its deformation, which a mesh view draws in grey beside it.

    The edges leave the colors of a field shown on the deformed mesh as they are.
    """

    #: 0 is invisible, and 1 opaque
    opacity: float = attrs.field(
        default=1.0,
        converter=float,
        validator=attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(1)),
    )


@attrs.frozen
class UndeformedSurface:
    """The surface of a mesh before its deformation, which a mesh view draws in grey beside it.

    Where it stands in front of the deformed mesh, it greys the colors of a field shown there.
    """

    #: 0 is invisible, and 1 opaque
    opacity: float = attrs.field(
        default=0.3,
        converter=float,
        validator=attrs.validators.and_(attrs.validators.ge(0), attrs.validators.le(1)),
    )


@define_view
class MeshView(EnlargeMixin, View):
    """An interactive 3D view of a mesh, its groups shown in their own colors, or a field.

    Qt draws it with VTK, which the `vtk` extra installs, and the web with three.js. The user
    rotates the mesh with the left button, pans with Shift and the left button, and zooms with the
    wheel. Textual doesn't render this view. Qt shows the `description` instead, without VTK or on a
    platform without OpenGL windows, such as Qt's ``offscreen`` one for tests, and the web in a
    browser without WebGL 2. With ``camera=None``, a `CameraPreset` or a `CameraSide`, the view fits
    the cells that it draws at its size. A user's move sets `camera`, and `fit_camera` fits the
    cells again from its side. With `orientation_axes`, axes in a corner turn the camera too: a
    click on the end of an axis looks from it, and a drag turns it. `clicked` emits the cell, the
    point and the groups that the user clicks. Once the mouse rests on the mesh, a text shows the
    numbers of the cell and of the nearest point, and the exact value of the field shown. With
    `shown_field`, the view colors the cells, of the shown groups only if any, by one of the mesh's
    fields, through `color_scale`, and shows the scale's legend. With `deformation`, the view moves
    each point by a field on the points, such as a displacement, times `deformation_scale`: the
    deformed shape shows, magnified, and the view fits it. `undeformed` draws the mesh before its
    deformation too, in grey, and the view then fits both. A button saves the view's image as a PNG
    file: the title, the mesh as shown, twice its size on the screen, and the legend, on a light
    background whatever the theme.
    A study saves `camera`, `shown_groups`, `other_cells`, `shown_field`, `shown_component`,
    `deformation` and `deformation_scale`, but not the mesh, nor the scale and its range.
    """

    _renderer_key = "mesh"
    can_fill = True

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    mesh: Optional[Mesh] = attrs.field(default=None, metadata={OMIT: True})
    #: what the mesh shows, for a screen reader and where the view cannot show
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the groups shown, each in its color, the other cells as `other_cells` says; empty: the
    #: whole mesh, in one color. A name that the mesh doesn't have shows nothing
    shown_groups: list[str] = attrs.field(factory=list[str])
    #: how the cells in none of the shown groups are drawn, while groups are shown
    other_cells: OtherCells = attrs.field(default=OtherCells.TRANSPARENT)
    #: the name of the field that colors the cells; None: the groups' colors. A name that the
    #: mesh doesn't have shows the cells in grey
    shown_field: Optional[str] = attrs.field(default=None)
    #: the component of the field shown, from 0; None: the magnitude of its components. A
    #: component that the field doesn't have shows the cells in grey
    shown_component: Optional[int] = attrs.field(default=None)
    #: the values of the scale's ends; None: the lowest and the highest of the component shown
    field_range: Optional[tuple[float, float]] = attrs.field(
        default=None,
        converter=_field_range,
        validator=_check_field_range,
        metadata={OMIT: True},
    )
    #: the colors of the field's values
    color_scale: ColorScale = attrs.field(factory=ColorScale.sequential, metadata={OMIT: True})
    #: how the legend writes the field's values, e.g. "{:.3g}"; "": the digits that tell them
    #: apart
    value_format: str = attrs.field(
        default="", validator=[_check_value_format], metadata={OMIT: True}
    )
    #: the name of the field on the points, of 2 or 3 components, that moves each point by its
    #: value times `deformation_scale`; None: the points where the mesh has them. A name that
    #: the mesh doesn't have, a field on the cells or their corners, or of another count of
    #: components, moves none
    deformation: Optional[str] = attrs.field(default=None)
    #: what the deformation's values are multiplied by, to see a small one; 0 moves no point
    deformation_scale: float = attrs.field(
        default=1.0, converter=float, validator=_check_deformation_scale
    )
    #: how the mesh before its deformation is drawn beside the deformed one, in grey: its
    #: edges or its surface, of the shown groups only if any; None: not drawn. Nothing without a
    #: deformation, or at a scale of 0
    undeformed: Union[UndeformedEdges, UndeformedSurface, None] = attrs.field(
        default=None, metadata={OMIT: True}
    )
    #: the legend's name of the magnitude, e.g. "Displacement (Magnitude)"
    magnitude_text: str = attrs.field(default=T("Magnitude"), metadata={UI_TEXT: True})
    #: the text that shows where the mouse rests, by what each line is for: "cell" and "point",
    #: with ``{number}``, "value", with ``{field}`` and ``{value}``, and "value_of_cell", with
    #: the three, for a 2D cell that shows the value of the 3D cell under it. A text left out
    #: has no line, and an empty dict shows nothing
    hover_texts: dict[str, str] = attrs.field(
        factory=lambda: dict(MESH_HOVER_TEXTS),
        validator=[_check_hover_texts],
        metadata={UI_TEXT: True},
    )
    #: the text of the button that saves the view's image
    save_image_text: str = attrs.field(default=T("Save Image"), metadata={UI_TEXT: True})
    #: True draws the cells' edges
    edges: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the width of the cells' edges on the screen, in pixels; line cells keep their own
    edge_width: float = attrs.field(
        default=1.0, converter=float, validator=_check_edge_width, metadata={OMIT: True}
    )
    #: the color of the cells' edges, as #rrggbb, in both themes
    edge_color: str = attrs.field(
        default=MESH_EDGE_COLOR, validator=_check_edge_color, metadata={OMIT: True}
    )
    #: True shows the axes in the top right corner; a click on an end of one looks from it, a
    #: drag on them turns the camera
    orientation_axes: bool = attrs.field(default=False, metadata={OMIT: True})
    #: None fits the cells drawn, from the default side; a preset or a `CameraSide` fits them
    #: from its side; a `MeshCamera` stays where it is
    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(default=None)
    height: int = attrs.field(default=400, validator=attrs.validators.ge(1), metadata={OMIT: True})
    #: the user moved the camera; `camera` already holds the new one
    camera_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the user clicked the mesh without a drag, or pressed Enter, which picks at the center of
    #: the view: the cell, the point and the groups there. Nothing beside the mesh
    clicked: Signal[MeshPick] = attrs.Factory(Signal[MeshPick])

    @staticmethod
    def fitted_camera(mesh: Optional[Mesh]) -> MeshCamera:
        """Get a camera that shows the whole mesh in a square view.

        From `CameraPreset.ISO`, or `TOP` for a flat mesh: the side that ``camera=None`` shows.
        Of the mesh as it is: a view's deformation doesn't change it.
        """
        bounds = _bounds(mesh)
        return _fit(bounds, _preset_side(_default_preset(bounds))).camera(1.0)

    @staticmethod
    def preset_camera(mesh: Optional[Mesh], preset: CameraPreset) -> MeshCamera:
        """Get a camera that shows the whole mesh in a square view, from the side `preset` names.

        Of the mesh as it is: a view's deformation doesn't change it.
        """
        return _fit(_bounds(mesh), _preset_side(preset)).camera(1.0)

    def fit_camera(self) -> None:
        """Fit the cells drawn again, from the side that the camera looks from.

        A `MeshCamera`, such as the user's, becomes its `CameraSide`: the view keeps its
        direction and its way up, and places the camera at its size. Another camera already
        fits the cells drawn, and stays.
        """
        if isinstance(self.camera, MeshCamera):
            self.camera = self.camera.side()


def _structure_camera(
    value: object, _type: object
) -> Union[MeshCamera, CameraPreset, CameraSide, None]:
    """Get a saved camera: None, a preset's name, a side's fields, or a camera's fields."""
    if value is None:
        return None
    if isinstance(value, str):
        return CameraPreset(value)
    if isinstance(value, dict) and "direction" in value:
        return CONVERTER.structure(value, CameraSide)
    return CONVERTER.structure(value, MeshCamera)


# a union of classes and an enum, which cattrs doesn't tell apart on its own
CONVERTER.register_structure_hook(
    Union[MeshCamera, CameraPreset, CameraSide, None],
    _structure_camera,
)


def _bounds(mesh: Optional[Mesh]) -> tuple[float, float, float, float, float, float]:
    bounds = mesh.bounds() if mesh is not None else None
    return bounds or (-1.0, 1.0, -1.0, 1.0, -1.0, 1.0)


def _points_box(points: NDArray[Any]) -> tuple[float, float, float, float, float, float]:
    """Get x_min, x_max, y_min, y_max, z_min, z_max of some points."""
    # column by column: a reduction along the rows of a large array reads it 6 times slower
    x, y, z = points.T
    return (
        float(x.min()),
        float(x.max()),
        float(y.min()),
        float(y.max()),
        float(z.min()),
        float(z.max()),
    )


def _default_preset(bounds: tuple[float, float, float, float, float, float]) -> CameraPreset:
    """Get the side that ``camera=None`` shows a mesh of `bounds` from: top if flat, else iso."""
    return CameraPreset.TOP if bounds[4] == bounds[5] else CameraPreset.ISO


#: the share of a view's width and height that a fitted mesh takes at most
_FIT_SHARE = 0.9


class MeshFit(NamedTuple):
    """A camera's side and what it fits, which a backend places at its view's width.

    Each backend draws a fitted camera itself, as the width of its view changes: only the
    distance depends on the width, through `camera`.
    """

    focal_point: tuple[float, float, float]
    #: from the focal point to the camera, of length 1
    direction: tuple[float, float, float]
    view_up: tuple[float, float, float]
    #: for each corner of the box of the cells drawn: how far it stands toward the camera from
    #: the focal point, and the distances past it at which it fits the view's width, in a view
    #: as wide as high, and the view's height
    spans: tuple[tuple[float, float, float], ...]

    def camera(self, aspect: float) -> MeshCamera:
        """Get the nearest camera that fits the box in a view `aspect` times as wide as high."""
        distance = max(toward + max(width / aspect, height) for toward, width, height in self.spans)
        return MeshCamera(
            position=tuple(f + d * distance for f, d in zip(self.focal_point, self.direction)),
            focal_point=self.focal_point,
            view_up=self.view_up,
        )


def mesh_fit(
    mesh: Optional[Mesh],
    groups: Sequence[str],
    other_cells: OtherCells,
    side: Union[CameraPreset, CameraSide, None],
    move: Optional[MeshMove] = None,
) -> MeshFit:
    """Get the fit of the cells that a view draws from `side`, or from its default side.

    With `OtherCells.HIDDEN`, the box of the shown groups' cells; otherwise, of the mesh. With
    `move`, the box of the points moved, and with its `fits_undeformed`, of the points before
    too. The default side is the one of the mesh as it is: a deformation that moves a
    flat mesh out of its plane doesn't turn the view.
    """
    bounds = _bounds(mesh)
    if side is None:
        side = _default_preset(bounds)
    if isinstance(side, CameraPreset):
        side = _preset_side(side)
    return _fit(_drawn_bounds(mesh, groups, other_cells, bounds, move), side)


def _drawn_bounds(
    mesh: Optional[Mesh],
    groups: Sequence[str],
    other_cells: OtherCells,
    bounds: tuple[float, float, float, float, float, float],
    move: Optional[MeshMove],
) -> tuple[float, float, float, float, float, float]:
    """Get the box of the cells that a view draws, as `Mesh.bounds` gives it.

    The shown groups' cells with `OtherCells.HIDDEN`, or the whole mesh, whose box is `bounds`
    without a move, also when the groups have no cell: a view then draws nothing.
    """
    if mesh is None or len(mesh.points) == 0:
        return bounds
    drawn = _drawn_points(mesh, groups, other_cells)
    points = mesh.points if drawn is None else mesh.points[drawn]
    box = bounds if drawn is None else _points_box(points)
    if move is None:
        return box
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    displacement, scale, fits_undeformed = move
    with np.errstate(over="ignore", invalid="ignore"):  # the check below
        moved = _points_box(
            points + scale * (displacement if drawn is None else displacement[drawn])
        )
    # past the 32-bit numbers that the backends draw, no camera can show the points moved
    largest = float(np.finfo(np.float32).max)
    if not all(abs(end) <= largest for end in moved):
        return box
    if not fits_undeformed:
        return moved
    return (
        min(box[0], moved[0]),
        max(box[1], moved[1]),
        min(box[2], moved[2]),
        max(box[3], moved[3]),
        min(box[4], moved[4]),
        max(box[5], moved[5]),
    )


def _drawn_points(
    mesh: Mesh, groups: Sequence[str], other_cells: OtherCells
) -> Optional[NDArray[Any]]:
    """Get whether the shown groups' cells have each point of `mesh`, while they show alone.

    None when the box is the whole mesh's: the other cells are drawn, or the groups have no cell.
    """
    if len(groups) == 0 or other_cells is not OtherCells.HIDDEN:
        return None
    import numpy as np  # noqa: PLC0415 (the mesh extra's: the core imports without it)

    numbers = mesh.group_cells(groups)
    if len(numbers) == 0:
        return None
    # the points of the cells, each once: cells share most of their corners
    drawn = np.zeros(len(mesh.points), dtype=bool)
    # the cells are numbered kind after kind, in the order of `cells`; the numbers are sorted
    start = 0
    for indices in mesh.cells.values():
        end = start + len(indices)
        low, high = np.searchsorted(numbers, [start, end])
        drawn[indices[numbers[low:high] - start]] = True
        start = end
    return drawn


def _fit(bounds: tuple[float, float, float, float, float, float], side: CameraSide) -> MeshFit:
    x_min, x_max, y_min, y_max, z_min, z_max = bounds
    center = ((x_min + x_max) / 2, (y_min + y_max) / 2, (z_min + z_max) / 2)
    direction, view_up = side.direction, side.view_up
    # the screen's right and up: the camera looks along -direction
    right = _unit(_cross((-direction[0], -direction[1], -direction[2]), view_up))
    up = _cross(right, (-direction[0], -direction[1], -direction[2]))
    # the tangent of half the angle that a fitted box takes, top to bottom
    slope = math.tan(math.radians(MESH_VIEW_ANGLE / 2)) * _FIT_SHARE
    spans = []
    for x in (x_min, x_max):
        for y in (y_min, y_max):
            for z in (z_min, z_max):
                corner = (x - center[0], y - center[1], z - center[2])
                spans.append(
                    (
                        _dot(corner, direction),
                        abs(_dot(corner, right)) / slope,
                        abs(_dot(corner, up)) / slope,
                    )
                )
    nearest = max(toward for toward, _width, _height in spans)
    if all(width == 0 and height == 0 for _toward, width, height in spans):
        # a point or a line along the sight, with no size on the screen: any distance fits it
        spans = [(nearest, 0.0, nearest or 1.0)]
    return MeshFit(center, direction, view_up, tuple(spans))


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.hypot(*a)
    return (a[0] / length, a[1] / length, a[2] / length)
