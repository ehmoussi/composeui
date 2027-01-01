"""A VTK view of a mesh in a Widgets layout, loaded only when an application shows a mesh."""

from __future__ import annotations

import ctypes
import functools
import math
import weakref
from operator import itemgetter
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401 (registers the OpenGL classes)
from qtpy.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import (
    QColor,
    QFocusEvent,
    QHideEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QOpenGLContext,
    QPainter,
    QPalette,
    QSurfaceFormat,
    QWheelEvent,
)
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget
from typing_extensions import assert_never, override
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import (
    mutable,
    vtkCommand,
    vtkIdList,
    vtkLookupTable,
    vtkPoints,
    vtkUnsignedCharArray,
)
from vtkmodules.vtkCommonDataModel import (
    vtkCellArray,
    vtkDataObject,
    vtkPolyData,
    vtkStaticCellLocator,
)
from vtkmodules.vtkFiltersGeneral import vtkWarpVector
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleTrackballCamera
from vtkmodules.vtkInteractionWidgets import (
    vtkCameraOrientationRepresentation,
    vtkCameraOrientationWidget,
)
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkLight,
    vtkMapper,
    vtkPolyDataMapper,
    vtkRenderer,
)
from vtkmodules.vtkRenderingOpenGL2 import vtkGenericOpenGLRenderWindow
from vtkmodules.vtkRenderingUI import vtkGenericRenderWindowInteractor

from composeui.core._views.meshes import (
    MESH_AMBIENT,
    MESH_AXIS_COLORS,
    MESH_BAND_ENTRIES,
    MESH_DRAG_DISTANCE,
    MESH_EDGE_COLOR,
    MESH_HOVER_GAP,
    MESH_LIGHT_POSITION,
    MESH_LINE_REACH,
    MESH_LINE_SLANT,
    MESH_LINE_WIDTH,
    MESH_OTHER_GREY,
    MESH_OTHER_OPACITY,
    MESH_REST_DELAY,
    MESH_SAME_DEPTH,
    MeshSpot,
    cells_outside,
    corner_numbers,
    first_values,
    has_same_cells,
    mesh_faces,
    mesh_table,
)
from composeui.core.backend import series_color
from composeui.core.view import (
    FieldLocation,
    Mesh,
    MeshCamera,
    OtherCells,
    UndeformedEdges,
    UndeformedSurface,
)
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qopengl import use_vtk_profile_by_default, with_vtk_profile
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from collections.abc import Callable

    from numpy.typing import NDArray
    from qtpy.QtGui import QOffscreenSurface, QSurface
    from vtkmodules.vtkCommonCore import vtkObject
    from vtkmodules.vtkCommonDataModel import vtkDataSetAttributes

    from composeui.core._views.meshes import FieldColoring, MeshFit, PartFaces
    from composeui.core.colorscale import ColorScale

#: the lightness of a color past which a background is light
_LIGHT = 128
#: how many pixels of a saved image a pixel of the screen gives: sharp in a document
IMAGE_SCALE = 2
#: how far a group's faces come forward, in the units of VTK's polygon offset: a group of faces
#: lies on the surface of the cells around it, and would flicker through them
_GROUP_OFFSET = -2.0

#: the name of the array of a field's positions on the scale, on a surface's points or cells
_FIELD_ARRAY = "composeui field"
#: the name of the array of how far the deformation moves each of a surface's points
_DEFORMATION_ARRAY = "composeui deformation"
#: the names of the arrays of the mesh's number of each of a surface's points and cells, by
#: which it takes the values of any field (`_put_values`, `_own_corners`)
_POINT_ARRAY = "composeui point"
_CELL_ARRAY = "composeui cell"
#: the name of the array of the mesh's number of the cell whose value colors each of a surface's
#: cells first, where 2D cells can lie on 3D ones (`own_places`)
_VALUE_CELL_ARRAY = "composeui value cell"

# VTK's mappers resolve faces at the same depth only in this mode, which is process-wide
vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()


def _put_values(
    surface: vtkPolyData, coloring: FieldColoring | None, displacement: NDArray[Any] | None
) -> vtkPolyData:
    """Get `surface` with a field's positions on the scale, and how far each point moves.

    It shares the points and the cells of `surface`, which stays as it is. A field on the cells'
    corners is not put here: it needs points of its own (`_own_corners`).
    """
    output = vtkPolyData()
    output.ShallowCopy(surface)
    if surface.GetNumberOfCells() == 0:
        return output  # `_surface` gives it no array of numbers
    points = vtk_to_numpy(surface.GetPointData().GetArray(_POINT_ARRAY))
    if displacement is not None:
        _add_array(output.GetPointData(), _DEFORMATION_ARRAY, displacement[points])
    if coloring is None or coloring.on is FieldLocation.CORNERS:
        return output
    if coloring.on is FieldLocation.POINTS:
        _add_array(output.GetPointData(), _FIELD_ARRAY, coloring.positions[points])
    elif coloring.on is FieldLocation.CELLS:
        cells = vtk_to_numpy(surface.GetCellData().GetArray(_CELL_ARRAY))
        first_cells = surface.GetCellData().GetArray(_VALUE_CELL_ARRAY)
        firsts = cells if first_cells is None else vtk_to_numpy(first_cells)
        _add_array(
            output.GetCellData(), _FIELD_ARRAY, first_values(coloring.positions, firsts, cells)
        )
    else:
        assert_never(coloring.on)
    return output


def _surface(mesh: Mesh, part: PartFaces) -> vtkPolyData:
    """Get the faces and the lines of a part of `mesh`, with the points that they use.

    Each point and cell keeps its number in the mesh, by which the surface takes the values of
    any field (`_put_values`). A quad stays whole: VTK draws the edges of its polygons, and would
    draw the diagonal between two triangles.
    """
    surface = vtkPolyData()
    kept = []
    for faces, own in part.faces:
        drawn = np.flatnonzero(own.is_drawn)
        drawn = drawn[np.argsort(faces.cells[drawn], kind="stable")]  # a cell's faces together
        corners = _from_lowest(faces.points[drawn], faces.is_solid[drawn])
        kept.append((corners, faces.cells[drawn], own.value_cells[drawn]))
    cells = np.concatenate([part.segment_cells, *(numbers for _points, numbers, _values in kept)])
    if len(cells) == 0:
        return surface
    is_used = np.zeros(len(mesh.points), dtype=bool)
    for indices in (part.segments, *(points for points, _numbers, _values in kept)):
        is_used[indices] = True
    used = np.flatnonzero(is_used)
    # each point's number among those used
    numbers = np.cumsum(is_used) - 1
    points = vtkPoints()
    points.SetData(numpy_to_vtk(mesh.points[used], deep=True))
    surface.SetPoints(points)
    if len(part.segments) > 0:
        surface.SetLines(_cell_array([numbers[part.segments]]))
    surface.SetPolys(_cell_array([numbers[points] for points, _numbers, _values in kept]))
    _add_array(surface.GetPointData(), _POINT_ARRAY, used)
    _add_array(surface.GetCellData(), _CELL_ARRAY, cells)
    # the cell whose value colors each cell first, where a 2D cell lies on a 3D one
    values = np.concatenate([part.segment_cells, *(first for _points, _numbers, first in kept)])
    if not np.array_equal(values, cells):
        _add_array(surface.GetCellData(), _VALUE_CELL_ARRAY, values)
    return surface


def _from_lowest(points: NDArray[Any], is_solid: NDArray[Any]) -> NDArray[Any]:
    """Get the faces with the lowest point of each 3D cell's first, in the same turn.

    The first corner sets the diagonal that VTK splits a quad at to color it: so does its own
    filter of surfaces, and two cells' views of one face are then split alike.
    """
    first = np.where(is_solid, points.argmin(axis=1), 0)
    turns = (first[:, None] + np.arange(points.shape[1])) % points.shape[1]
    return np.take_along_axis(points, turns, axis=1)


def _cell_array(blocks: list[NDArray[Any]]) -> vtkCellArray:
    """Get VTK's cells of `blocks`, each an array of a row of points per cell."""
    sizes = np.concatenate([np.full(len(block), block.shape[1]) for block in blocks])
    cells = vtkCellArray()
    cells.SetData(
        numpy_to_vtkIdTypeArray(np.append(0, np.cumsum(sizes)).astype(np.int64), deep=True),
        numpy_to_vtkIdTypeArray(
            np.concatenate([block.reshape(-1) for block in blocks]).astype(np.int64), deep=True
        ),
    )
    return cells


def _add_array(data: vtkDataSetAttributes, name: str, values: NDArray[Any]) -> None:
    array = numpy_to_vtk(values, deep=True)
    array.SetName(name)
    data.AddArray(array)


def _map_field(mapper: vtkPolyDataMapper, table: vtkLookupTable, on: FieldLocation) -> None:
    """Color the mapper's surface by a field's positions on the scale, through `table`."""
    # the positions interpolated across a face, then colored: not the corners' colors blended,
    # which would muddy them
    mapper.SetLookupTable(table)
    mapper.UseLookupTableScalarRangeOn()
    mapper.InterpolateScalarsBeforeMappingOn()
    mapper.SetColorModeToMapScalars()
    mapper.SelectColorArray(_FIELD_ARRAY)
    if on is FieldLocation.POINTS:
        mapper.SetScalarModeToUsePointFieldData()
    elif on is FieldLocation.CELLS:
        mapper.SetScalarModeToUseCellFieldData()
    elif on is FieldLocation.CORNERS:
        # a point per corner (`_own_corners`)
        mapper.SetScalarModeToUsePointFieldData()
    else:
        assert_never(on)


def _own_corners(surface: vtkPolyData, mesh: Mesh, positions: NDArray[Any]) -> vtkPolyData:
    """Get `surface` with a point of its own at each corner of each face and line.

    Each point takes its corner's position on the scale, of `positions`, a position per corner
    of the mesh's cells: two cells that share a point each have their own value there, which a
    shared point can't show. The deformation's array follows the points.
    """
    point_numbers = vtk_to_numpy(surface.GetPointData().GetArray(_POINT_ARRAY))
    cell_numbers = vtk_to_numpy(surface.GetCellData().GetArray(_CELL_ARRAY))
    value_array = surface.GetCellData().GetArray(_VALUE_CELL_ARRAY)
    value_numbers = cell_numbers if value_array is None else vtk_to_numpy(value_array)
    coordinates = vtk_to_numpy(surface.GetPoints().GetData())
    displacement = surface.GetPointData().GetArray(_DEFORMATION_ARRAY)
    output = vtkPolyData()
    taken: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    corner_places: list[NDArray[Any]] = [np.zeros(0, dtype=np.int64)]
    # a surface of a mesh's cells has lines and polygons, its cells in that order
    first_cell = surface.GetNumberOfVerts()
    first_point = 0
    for cells, put in (
        (surface.GetLines(), output.SetLines),
        (surface.GetPolys(), output.SetPolys),
    ):
        offsets = vtk_to_numpy(cells.GetOffsetsArray()).astype(np.int64)
        connectivity = vtk_to_numpy(cells.GetConnectivityArray()).astype(np.int64)
        count = len(offsets) - 1
        sizes = np.diff(offsets)
        corner_places.append(np.repeat(np.arange(first_cell, first_cell + count), sizes))
        taken.append(connectivity)
        own = vtkCellArray()
        own.SetData(
            numpy_to_vtkIdTypeArray(offsets, deep=True),
            numpy_to_vtkIdTypeArray(
                np.arange(first_point, first_point + len(connectivity), dtype=np.int64), deep=True
            ),
        )
        put(own)
        first_cell += count
        first_point += len(connectivity)
    corners = np.concatenate(taken)
    points = vtkPoints()
    points.SetData(numpy_to_vtk(coordinates[corners], deep=True))
    output.SetPoints(points)
    places = np.concatenate(corner_places)
    numbers = corner_numbers(mesh, cell_numbers[places], point_numbers[corners])
    value_corners = (
        numbers
        if value_array is None
        else corner_numbers(mesh, value_numbers[places], point_numbers[corners])
    )
    values = first_values(positions, value_corners, numbers)
    _add_array(output.GetPointData(), _FIELD_ARRAY, values)
    if displacement is not None:
        _add_array(output.GetPointData(), _DEFORMATION_ARRAY, vtk_to_numpy(displacement)[corners])
    return output


class MeshHit(NamedTuple):
    """A face or a line cell of the image, at a place of the canvas."""

    #: the index of its color, a shown group's or the whole mesh's; None for the other cells
    color: int | None
    spot: MeshSpot


class _Ray(NamedTuple):
    """A line from the camera through a point of the screen.

    Of `toward`, the part along the sight is 1: a point `depth` times it from `start` stands at
    this depth.
    """

    start: NDArray[Any]
    toward: NDArray[Any]
    #: the camera's sight, right and up, of length 1, a row each
    axes: NDArray[Any]
    #: the depths that the image starts and ends at
    near: float
    far: float
    #: a pixel's size at the depth 1
    pixel: float

    def at(self, depth: float) -> NDArray[Any]:
        place: NDArray[Any] = self.start + depth * self.toward
        return place


class _Found(NamedTuple):
    """What a ray meets: a cell of a surface drawn, by its number there, and where."""

    surface: _PickSurface
    cell: int
    depth: float
    toward: NDArray[Any]


class _PickSurface:
    """A surface drawn, where the deformation moves it, ready to find what a ray meets."""

    def __init__(
        self,
        surface: vtkPolyData,
        color: int | None,
        displacement: NDArray[Any] | None,
        scale: float,
    ) -> None:
        self.color = color
        self._numbers = vtk_to_numpy(surface.GetPointData().GetArray(_POINT_ARRAY))
        self._cells = vtk_to_numpy(surface.GetCellData().GetArray(_CELL_ARRAY))
        value_cells = surface.GetCellData().GetArray(_VALUE_CELL_ARRAY)
        self._value_cells = self._cells if value_cells is None else vtk_to_numpy(value_cells)
        points = vtk_to_numpy(surface.GetPoints().GetData())
        if displacement is not None:
            points = points + scale * displacement[self._numbers]
        self._points = points
        self._segments = vtk_to_numpy(surface.GetLines().GetConnectivityArray()).reshape(-1, 2)
        self._locator: vtkStaticCellLocator | None = None
        if surface.GetNumberOfPolys() > 0:
            faces = vtkPolyData()  # alone: the lines are found by their distance on the screen
            moved = vtkPoints()
            moved.SetData(numpy_to_vtk(points, deep=True))
            faces.SetPoints(moved)
            faces.SetPolys(surface.GetPolys())
            self._locator = vtkStaticCellLocator()
            self._locator.SetDataSet(faces)
            self._locator.BuildLocator()

    def nearest_face(self, ray: _Ray) -> _Found | None:
        """Find the nearest face that the ray crosses, from either side."""
        if self._locator is None:
            return None
        # references that VTK fills, which its types call numbers
        share: Any = mutable(0.0)
        number: Any = mutable(-1)
        side: Any = mutable(0)
        place, weights = [0.0] * 3, [0.0] * 3
        # not 0, with which VTK misses some faces that lie along an axis: their box is flat
        tolerance = 1e-9 * ray.far
        if not self._locator.IntersectWithLine(
            ray.at(ray.near).tolist(),
            ray.at(ray.far).tolist(),
            tolerance,
            share,
            place,
            weights,
            side,
            number,
        ):
            return None
        depth = ray.near + float(share) * (ray.far - ray.near)
        return _Found(self, len(self._segments) + int(number), depth, ray.toward)

    def nearest_line(self, ray: _Ray, farthest: float) -> tuple[float, _Found] | None:
        """Find the line nearest to the ray on the screen, and how far it is, in pixels.

        At most `MESH_LINE_REACH` pixels from it, and not behind the depth `farthest`.
        """
        if len(self._segments) == 0:
            return None
        sight, right, up = ray.axes
        away = self._points[self._segments] - ray.start
        depths = away @ sight
        # how far each end stands from the pointer at its depth, to the right and up
        gaps = np.stack([away @ side - depths * (ray.toward @ side) for side in (right, up)], -1)
        # the farther end last; of a line that crosses the image's start, the part past it
        is_turned = depths[:, 0] > depths[:, 1]
        depths[is_turned], gaps[is_turned] = depths[is_turned, ::-1], gaps[is_turned, ::-1]
        with np.errstate(divide="ignore", invalid="ignore"):  # the lines that `is_near` drops
            cut = np.clip((ray.near - depths[:, 0]) / (depths[:, 1] - depths[:, 0]), 0, 1)
            cut = np.where(depths[:, 0] < ray.near, cut, 0)
            gaps[:, 0] += cut[:, None] * (gaps[:, 1] - gaps[:, 0])
            starts = np.where(cut > 0, ray.near, depths[:, 0])
            # on the screen, in pixels from the pointer
            first = gaps[:, 0] / (starts * ray.pixel)[:, None]
            way = gaps[:, 1] / (depths[:, 1] * ray.pixel)[:, None] - first
            lengths = (way**2).sum(axis=1)
            shares = np.where(lengths > 0, -(first * way).sum(axis=1) / lengths, 0).clip(0, 1)
            places = first + shares[:, None] * way
            distances = np.hypot(places[:, 0], places[:, 1])
            at = 1 / ((1 - shares) / starts + shares / depths[:, 1])
            is_near = (depths[:, 1] >= ray.near) & (distances <= MESH_LINE_REACH) & (at <= farthest)
        if not is_near.any():
            return None
        index = int(np.where(is_near, distances, np.inf).argmin())
        x, y = places[index] * ray.pixel
        found = _Found(self, index, float(at[index]), ray.toward + x * right + y * up)
        return float(distances[index]), found

    def hit(self, cell: int, place: NDArray[Any]) -> MeshHit:
        """Get the mesh's numbers of a cell of this surface, and of its point nearest to `place`."""
        if cell < len(self._segments):
            corners = self._segments[cell]
        else:
            assert self._locator is not None  # it found the face
            ids = vtkIdList()
            self._locator.GetDataSet().GetCellPoints(cell - len(self._segments), ids)
            corners = np.array([ids.GetId(index) for index in range(ids.GetNumberOfIds())])
        distances = np.linalg.norm(self._points[corners] - place, axis=1)
        point = self._numbers[corners[distances.argmin()]]
        spot = MeshSpot(int(self._cells[cell]), int(self._value_cells[cell]), int(point))
        return MeshHit(self.color, spot)


def _nearest_face(surfaces: list[_PickSurface], ray: _Ray) -> _Found | None:
    """Find the nearest face of `surfaces`.

    The other cells come last: a group's face wins at the same depth, as it is drawn.
    """
    found: _Found | None = None
    for surface in surfaces:
        face = surface.nearest_face(ray)
        gap = MESH_SAME_DEPTH if surface.color is None else 0
        if face is not None and (found is None or face.depth <= found.depth * (1 - gap)):
            found = face
    return found


def _nearest(surfaces: list[_PickSurface], ray: _Ray) -> _Found | None:
    """Find what `surfaces` show on the ray: the nearest face, or a line that it doesn't hide."""
    found = _nearest_face(surfaces, ray)
    # on a face that slants, the line's place can be farther than the pointer's
    slant = 1 + MESH_LINE_SLANT * MESH_LINE_REACH * ray.pixel
    farthest = math.inf if found is None else found.depth * slant
    lines = [
        near for surface in surfaces if (near := surface.nearest_line(ray, farthest)) is not None
    ]
    if len(lines) == 0:
        return found
    _distance, line = min(lines, key=itemgetter(0))
    # a line behind the face drawn at its own place is hidden
    face = _nearest_face(surfaces, ray._replace(toward=line.toward))
    is_hidden = face is not None and line.depth > face.depth * (1 + MESH_SAME_DEPTH)
    return found if is_hidden else line


def _fill_table(table: vtkLookupTable, scale: ColorScale) -> None:
    """Put the colors of `scale` from 0 to 1 in `table`, as VTK maps a field's positions."""
    colors = mesh_table(scale)
    if scale.bands is not None:
        colors = [color for color in colors for _ in range(MESH_BAND_ENTRIES // scale.bands)]
    table.SetNumberOfTableValues(len(colors))
    for index, color in enumerate(colors):
        table.SetTableValue(index, *_rgb(color), 1.0)
    table.SetTableRange(0.0, 1.0)


def _same_positions(coloring: FieldColoring | None, other: FieldColoring | None) -> bool:
    """Tell whether two colorings put the same values on the mesh: no field, or one array."""
    if coloring is None or other is None:
        return coloring is other
    # by identity: a renderer keeps the positions while only the colors change
    return coloring.positions is other.positions and coloring.on is other.on


#: the OpenGL constants that the canvas uses with Qt's functions
_GL_DRAW_FRAMEBUFFER = 0x8CA9
_GL_COLOR_BUFFER_BIT = 0x4000
_GL_NEAREST = 0x2600
_GL_LEQUAL = 0x0203
_GL_DEPTH_TEST = 0x0B71
#: the channels that OpenGL writes: red, green, blue and alpha
_ALPHA_ONLY = (False, False, False, True)
_ALL_CHANNELS = (True, True, True, True)
#: whether VTK may draw: only in a context that it initialized
_READY, _NOT_READY = True, False
#: VTK's events for a press and a release of each mouse button
_BUTTON_EVENTS = {
    Qt.MouseButton.LeftButton: ("LeftButtonPressEvent", "LeftButtonReleaseEvent"),
    Qt.MouseButton.MiddleButton: ("MiddleButtonPressEvent", "MiddleButtonReleaseEvent"),
    Qt.MouseButton.RightButton: ("RightButtonPressEvent", "RightButtonReleaseEvent"),
}
#: the signature of the function that finds an OpenGL function by its name, for VTK
_GetProcAddress = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)


def _find_gl_function(name: bytes) -> int:
    # the current context's: OpenGL's functions are process-wide in VTK, which may look one up
    # after the widget whose context loaded them is gone. VTK looks them up in
    # OpenGLInitContext, with the widget's context current
    return int(QOpenGLContext.currentContext().getProcAddress(name) or 0)


#: VTK finds OpenGL's functions through Qt's, on every platform
_LOADER = _GetProcAddress(_find_gl_function)


def _surface_format() -> QSurfaceFormat:
    """Get the canvas's format: VTK's profile, a depth and a stencil buffer, and alpha."""
    surface_format = with_vtk_profile(QSurfaceFormat())
    surface_format.setDepthBufferSize(24)
    surface_format.setStencilBufferSize(8)
    surface_format.setAlphaBufferSize(8)
    return surface_format


class _Press(NamedTuple):
    """A mouse button pressed on the canvas, before the pointer moves enough for a drag."""

    button: Qt.MouseButton
    position: QPointF
    modifiers: Qt.KeyboardModifier


def _observe(source: vtkObject, event: int, method: Callable[[object, str], None]) -> None:
    """Call a widget's bound `method` on each `event` of `source`, while the widget lives.

    VTK would hold the widget by its method, often where Python's garbage collector can't see it:
    the widget and its mesh would stay in memory once the widget is deleted.
    """
    reference = weakref.WeakMethod(method)

    def call(caller: object, name: str) -> None:
        method = reference()
        if method is not None:
            method(caller, name)

    source.AddObserver(event, call)


class _CanvasContext:
    """The OpenGL context of a canvas, for its VTK render window, until Qt destroys it.

    Apart from the canvas, which it doesn't hold: Qt destroys the context while it deletes the
    canvas, and PySide then calls no method of that widget.
    """

    def __init__(self, render_window: vtkGenericOpenGLRenderWindow) -> None:
        # not the widget's `context()`: PySide refuses that object once the widget is being
        # deleted, when the release needs it. Nothing may call it later either: it gives this
        # same object, which PySide then ties to the widget
        context = QOpenGLContext.currentContext()
        assert context is not None
        self.context = context
        self._surface: QSurface | QOffscreenSurface | None = context.surface()
        self._render_window = render_window
        self._observers = [
            render_window.AddObserver(vtkCommand.WindowMakeCurrentEvent, self._make_current),
            render_window.AddObserver(vtkCommand.WindowIsCurrentEvent, self._is_current),
        ]
        # a partial, which the connection holds: of a method, it would hold this object weakly
        context.aboutToBeDestroyed.connect(functools.partial(self._release))

    def _make_current(self, _caller: object, _event: str) -> None:
        # the context's own call: the widget's would bind its framebuffer in VTK's place
        assert self._surface is not None
        self.context.makeCurrent(self._surface)

    def _is_current(self, _caller: object, _event: str) -> None:
        # the event's answer is a pointer that Python can't write: VTK reads this one instead
        self._render_window.SetIsCurrent(QOpenGLContext.currentContext() is self.context)

    def _release(self) -> None:
        """Free VTK's OpenGL objects while the context that holds them still exists."""
        self._render_window.Finalize()  # VTK makes the context current first
        self._render_window.SetReadyForRendering(_NOT_READY)
        for observer in self._observers:
            self._render_window.RemoveObserver(observer)
        # kept past its end, it crashes PySide once Qt puts another object at its address
        self._surface = None


class VtkCanvas(QOpenGLWidget):
    """A VTK render window drawn in Qt's own OpenGL widget, which the user turns with the mouse.

    VTK draws in the widget's OpenGL context, which Qt owns, then its frame is copied to the
    widget: no window of VTK's own, so it draws on Wayland as on X, Windows and macOS. The order
    of the calls follows pyvistaqt's widget and VTK's C++ ``QVTKOpenGLNativeWidget``. The canvas
    leaves VTK's keys out: they would change the view without the view's fields knowing.
    VTK hears of a press only once the pointer drags it: a click in place is no move of the camera.
    """

    #: the user clicked in place with the left button, here, or pressed Enter: at the center
    clicked = QtSignal(QPointF)
    #: the pointer is here, or Enter aims here; None: off the canvas, or a button held on it
    pointed = QtSignal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        use_vtk_profile_by_default()
        self.setFormat(_surface_format())
        self.setMouseTracking(True)  # VTK's style follows the pointer between the buttons
        self.render_window = vtkGenericOpenGLRenderWindow()
        self.render_window.SetReadyForRendering(_NOT_READY)
        self.interactor = vtkGenericRenderWindowInteractor()
        self.interactor.SetRenderWindow(self.render_window)
        self.interactor.SetInteractorStyle(vtkInteractorStyleTrackballCamera())
        # Qt paints: a render that VTK asks for is a paint that Qt schedules
        self.interactor.EnableRenderOff()
        _observe(self.interactor, vtkCommand.RenderEvent, self._request_paint)
        #: the widget's last OpenGL context, from initializeGL
        self._gl: _CanvasContext | None = None
        #: whether Enter last aimed at the center, and not the pointer
        self._is_aimed = False
        #: the press that isn't a drag yet, which VTK doesn't know
        self._press: _Press | None = None
        #: the buttons that VTK holds
        self._held: set[Qt.MouseButton] = set()

    @override
    def initializeGL(self) -> None:
        # again for each new context: Qt makes one when the widget moves to another window
        render_window = self.render_window
        self._gl = _CanvasContext(render_window)
        loader_address = ctypes.cast(_LOADER, ctypes.c_void_p).value
        render_window.SetOpenGLSymbolLoader2(int(loader_address or 0), 0)
        render_window.SetOwnContext(0)
        # the canvas copies each frame to the widget's framebuffer, which Qt makes again on
        # a resize: VTK's own copy would go to the one it saw here
        render_window.SetFrameBlitModeToNoBlit()
        render_window.OpenGLInitContext()
        render_window.OpenGLInit()
        state = render_window.GetState()
        state.Reset()
        state.vtkglDepthFunc(_GL_LEQUAL)  # Qt's is GL_LESS
        state.vtkglEnable(_GL_DEPTH_TEST)
        render_window.SetReadyForRendering(_READY)

    @override
    def resizeGL(self, width: int, height: int) -> None:
        ratio = self.devicePixelRatioF()  # VTK counts device pixels
        self.interactor.UpdateSize(max(1, round(width * ratio)), max(1, round(height * ratio)))

    @override
    def paintGL(self) -> None:
        render_window = self.render_window
        state = render_window.GetState()
        state.Reset()  # Qt drew with OpenGL since VTK last did: VTK reads its state again
        state.Push()
        state.vtkglDepthFunc(_GL_LEQUAL)
        render_window.Render()
        assert self._gl is not None
        functions = self._gl.context.extraFunctions()
        functions.glBindFramebuffer(_GL_DRAW_FRAMEBUFFER, self.defaultFramebufferObject())
        width, height = render_window.GetSize()
        render_window.BlitDisplayFramebuffer(
            0, 0, 0, width, height, 0, 0, width, height, _GL_COLOR_BUFFER_BIT, _GL_NEAREST
        )
        # an opaque frame: a compositor would blend a pixel whose alpha VTK left below 1
        functions.glColorMask(*_ALPHA_ONLY)
        functions.glClearColor(0.0, 0.0, 0.0, 1.0)
        functions.glClear(_GL_COLOR_BUFFER_BIT)
        functions.glColorMask(*_ALL_CHANNELS)
        state.Pop()

    def _request_paint(self, _caller: object, _event: str) -> None:
        self.update()

    def _send(self, name: str, position: QPointF, modifiers: Qt.KeyboardModifier) -> None:
        ratio = self.devicePixelRatioF()
        self.interactor.SetEventInformationFlipY(
            round(position.x() * ratio),
            round(position.y() * ratio),
            int(bool(modifiers & Qt.KeyboardModifier.ControlModifier)),
            int(bool(modifiers & Qt.KeyboardModifier.ShiftModifier)),
        )
        self.interactor.InvokeEvent(name)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() not in _BUTTON_EVENTS:
            return
        self.pointed.emit(None)
        press = _Press(event.button(), event.position(), event.modifiers())
        if event.buttons() == event.button():
            self._let_go()  # of a press whose release never came
            self._press = press
        else:  # a second button, while VTK or this canvas holds the first one
            self._start_drag()
            self._send_press(press)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() not in _BUTTON_EVENTS:
            return
        press, self._press = self._press, None
        if press is None:
            self._held.discard(event.button())
            name = _BUTTON_EVENTS[event.button()][1]
            self._send(name, event.position(), event.modifiers())
        elif press.button == Qt.MouseButton.LeftButton:
            self.clicked.emit(press.position)
        self._point(event)

    def _point(self, event: QMouseEvent) -> None:
        """Tell where the pointer is, unless a button is held."""
        self._is_aimed = False
        is_free = event.buttons() == Qt.MouseButton.NoButton
        is_inside = QRectF(self.rect()).contains(event.position())
        self._point_at(event.position() if is_free and is_inside else None)

    def _point_at(self, place: QPointF | None) -> None:
        # the app's callback of the click or of the drag may have disabled or hidden the view
        is_shown = self.isEnabled() and self.isVisible()
        self.pointed.emit(place if is_shown else None)

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() == Qt.MouseButton.NoButton:
            self._let_go()  # Qt told no release, such as to a widget hidden meanwhile
        self._point(event)
        if self._press is not None:
            distance = event.position() - self._press.position
            if math.hypot(distance.x(), distance.y()) < MESH_DRAG_DISTANCE:
                return  # a hand's tremble in a click
            self._start_drag()
        self._send("MouseMoveEvent", event.position(), event.modifiers())

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta != 0:
            self._start_drag()  # a zoom while a button is held: no click any more
            name = "MouseWheelForwardEvent" if delta > 0 else "MouseWheelBackwardEvent"
            self._send(name, event.position(), event.modifiers())

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self._let_go()  # a disabled widget gets no release
            self.pointed.emit(None)

    @override
    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._let_go()
        self.pointed.emit(None)

    @override
    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self.pointed.emit(None)

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self._is_aimed:  # the text that Enter brought goes with the focus
            self._is_aimed = False
            self.pointed.emit(None)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # nothing is searched during a drag
            if not event.isAutoRepeat() and self._press is None and not self._held:
                center = QRectF(self.rect()).center()
                self.clicked.emit(center)
                self._is_aimed = True
                self._point_at(center)
        else:
            super().keyPressEvent(event)

    def _start_drag(self) -> None:
        """Give VTK the press that became a drag, where it was."""
        press, self._press = self._press, None
        if press is not None:
            self._send_press(press)

    def _send_press(self, press: _Press) -> None:
        self._held.add(press.button)
        self._send(_BUTTON_EVENTS[press.button][0], press.position, press.modifiers)

    def _let_go(self) -> None:
        """End the press, and the drag where it is, whose release Qt doesn't tell."""
        self._press = None
        while self._held:
            self.interactor.InvokeEvent(_BUTTON_EVENTS[self._held.pop()][1])

    def click_vtk(self, position: QPointF) -> None:
        """Give VTK a click in place at `position`, such as on its axes in the corner."""
        for name in _BUTTON_EVENTS[Qt.MouseButton.LeftButton]:
            self._send(name, position, Qt.KeyboardModifier.NoModifier)

    def vtk_position(self, position: QPointF) -> tuple[int, int]:
        """Get a position of the canvas in VTK's pixels, up from its bottom."""
        ratio = self.devicePixelRatioF()
        _width, height = self.render_window.GetSize()
        return round(position.x() * ratio), height - 1 - round(position.y() * ratio)


def _style_axes(axes: vtkCameraOrientationWidget) -> None:
    """Draw the axes as the web does: dots of the axes' colors, no disc."""
    representation = vtkCameraOrientationRepresentation()  # typed, as GetRepresentation isn't
    axes.SetRepresentation(representation)
    representation.ContainerVisibilityOff()
    representation.SetXAxisColor(*_rgb(MESH_AXIS_COLORS[0]))
    representation.SetYAxisColor(*_rgb(MESH_AXIS_COLORS[1]))
    representation.SetZAxisColor(*_rgb(MESH_AXIS_COLORS[2]))


def _rgb(color: str) -> tuple[float, float, float]:
    return (int(color[1:3], 16) / 255, int(color[3:5], 16) / 255, int(color[5:7], 16) / 255)


#: Qt's QWIDGETSIZE_MAX, which qtpy doesn't export: no maximum height
_QWIDGETSIZE_MAX = 16777215


class HoverLabel(QLabel):
    """A text beside the pointer, once it has rested on the widget that the label covers.

    Not a tool tip, a window of its own that some Wayland compositors leave on the screen.
    """

    #: the pointer has rested, here: the text of this place is due (`show_text`)
    rested = QtSignal(QPointF)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._covered = parent
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFrameShape(QFrame.Shape.Box)
        self.setMargin(4)
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QPalette.ColorRole.ToolTipBase)
        self.setForegroundRole(QPalette.ColorRole.ToolTipText)
        self.hide()
        #: where the pointer rests; None off the widget, or while a button is held on it
        self._place: QPointF | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(round(MESH_REST_DELAY * 1000))
        self._timer.timeout.connect(self._tell)

    def point(self, place: QPointF | None) -> None:
        """Take the pointer's place; None: where nothing is searched."""
        if place is not None and self._place is not None:
            gap = place - self._place
            if math.hypot(gap.x(), gap.y()) < MESH_DRAG_DISTANCE:
                return  # a hand's tremble
        self._place = place
        self.rest_again()

    def rest_again(self) -> None:
        """Hide the text, of another place or of an image that changed, until the next rest."""
        self.hide()
        if self._place is None:
            self._timer.stop()
        else:
            self._timer.start()

    def _tell(self) -> None:
        self.rested.emit(self._place)

    def show_text(self, text: str) -> None:
        """Show `text` where the pointer rests; nothing if it is empty."""
        if self._place is None or text == "":
            return
        self.setText(text)
        self.adjustSize()
        self.move(
            self._beside(self._place.x(), self.width(), self._covered.width()),
            self._beside(self._place.y(), self.height(), self._covered.height()),
        )
        self.show()

    @staticmethod
    def _beside(at: float, size: int, room: int) -> int:
        """Get where the text starts: past the pointer, or before it at the far edge."""
        past = at + MESH_HOVER_GAP
        return max(0, round(at - MESH_HOVER_GAP - size if past + size > room else past))


class _Undeformed:
    """The surfaces of a mesh before its deformation, drawn in grey beside the deformed ones."""

    def __init__(self, renderer: vtkRenderer) -> None:
        self._renderer = renderer
        #: None: nothing is drawn
        self.look: UndeformedEdges | UndeformedSurface | None = None
        #: each surface drawn, with its actor
        self.drawn: list[tuple[vtkPolyData, vtkActor]] = []

    def show(self, surfaces: list[vtkPolyData], *, is_moved: bool) -> None:
        """Draw `surfaces` as `QMesh` made them: without a displacement or a field's values.

        Unless the deformation moves the mesh, `is_moved`, they stay hidden: the GPU keeps
        them for an animation that goes through a scale of 0.
        """
        if self.look is None:
            surfaces = []
        self._draw(surfaces)
        for _surface, actor in self.drawn:
            actor.SetVisibility(is_moved)

    def _draw(self, surfaces: list[vtkPolyData]) -> None:
        # the same actors for the same surfaces, such as at another scale: the GPU has theirs
        if [id(surface) for surface, _actor in self.drawn] == [id(surface) for surface in surfaces]:
            return
        for _surface, actor in self.drawn:
            self._renderer.RemoveActor(actor)
        self.drawn = [(surface, self._add_actor(surface)) for surface in surfaces]

    def _add_actor(self, surface: vtkPolyData) -> vtkActor:
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(surface)
        mapper.ScalarVisibilityOff()
        actor = vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetAmbient(MESH_AMBIENT)
        actor.GetProperty().SetDiffuse(1 - MESH_AMBIENT)
        self._renderer.AddActor(actor)
        return actor

    def style(self, color: str, edge_width: float, line_width: float) -> None:
        """Draw what shows in `color`, its edges and its line cells as wide as these pixels."""
        look = self.look
        if look is None:
            return
        for _surface, actor in self.drawn:
            prop = actor.GetProperty()
            prop.SetColor(*_rgb(color))
            prop.SetOpacity(look.opacity)
            if isinstance(look, UndeformedEdges):
                prop.SetRepresentationToWireframe()
                prop.LightingOff()  # an edge has no side for the lamp
                prop.SetLineWidth(edge_width)
            elif isinstance(look, UndeformedSurface):
                prop.SetRepresentationToSurface()
                prop.LightingOn()
                prop.SetLineWidth(line_width)
            else:
                assert_never(look)


class QMesh(QWidget):
    """A title above a VTK view of a mesh's surface, which the user rotates, pans and zooms."""

    #: the user moved the camera, and stopped
    camera_moved = QtSignal()
    #: the user clicked the image, or pressed Enter: a `MeshHit`
    clicked = QtSignal(object)
    #: the pointer has rested on the image, whose text is due (`HoverLabel.show_text`): a `MeshHit`
    rested = QtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title: QLabel = plain_label()
        header = QHBoxLayout()
        header.addWidget(self.title, 1)
        #: saves the view's image (`image`)
        self.save_image_button = QToolButton()
        self.save_image_button.setAutoRaise(True)
        header.addWidget(self.save_image_button)
        layout.addLayout(header)
        #: the title's row, which holds the buttons
        self.header = header
        self.canvas = VtkCanvas(self)
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self.canvas)
        layout.addStretch()  # the canvas has its height: the title stays on it
        self.renderer = vtkRenderer()
        render_window = self.canvas.render_window
        render_window.AddRenderer(self.renderer)
        style = self.canvas.interactor.GetInteractorStyle()
        _observe(style, vtkCommand.StartInteractionEvent, self._start_interaction)
        _observe(style, vtkCommand.EndInteractionEvent, self._end_interaction)
        self._set_up_drawing()
        #: what a fitted camera fits, while the view keeps no camera of its own
        self._fit: MeshFit | None = None
        #: the user's move started, and hasn't ended: a fit then keeps their camera
        self._is_moving = False
        #: the focal point and the distance of the camera when the user last pressed on the axes
        self._axes_start: tuple[tuple[float, float, float], float] = ((0.0, 0.0, 0.0), 1.0)
        self.canvas.clicked.connect(self._click)
        #: the text of what is under the pointer
        self.hover_label = HoverLabel(self.canvas)
        self.hover_label.rested.connect(self._tell)
        self.canvas.pointed.connect(self.hover_label.point)
        self.canvas.resized.connect(self.hover_label.rest_again)
        _observe(self.renderer.GetActiveCamera(), vtkCommand.ModifiedEvent, self._camera_modified)
        # QOpenGLWidget's signal, once its framebuffer takes the new size
        self.canvas.resized.connect(self._fit_width)
        #: each actor shown, with its series color's index, or None for the other cells' grey
        self.actors: list[vtkActor] = []
        self._colors: list[int | None] = []
        #: the last surfaces made (`_surfaces_of`): their mesh, what of it they show, and them
        self._surfaces: (
            tuple[Mesh, tuple[tuple[str, ...], bool], list[tuple[vtkPolyData, int | None]]] | None
        ) = None
        self._shown: tuple[Mesh | None, tuple[str, ...], OtherCells, FieldColoring | None] = (
            None,
            (),
            OtherCells.HIDDEN,
            None,
        )
        #: how far the deformation moves each of the mesh's points, and by what scale
        self._deformation: tuple[NDArray[Any] | None, float] = (None, 1.0)
        #: shows the view's own camera. A call, as Qt blocks this widget's signals while code
        #: disables or hides it
        self.put_camera_back: Callable[[], None] = lambda: None
        #: the surfaces drawn, ready to find what the pointer is on, once it was asked
        self._picked: list[_PickSurface] | None = None
        #: each actor's filter that moves its points, while a deformation shows
        self._warps: list[vtkWarpVector] = []
        #: draws the mesh before its deformation, in grey
        self.undeformed = _Undeformed(self.renderer)
        #: the field's colors, which the groups' actors map its positions through
        self.lookup_table: vtkLookupTable | None = None
        self._edges = True
        self._edge_width = 1.0
        self._edge_color = MESH_EDGE_COLOR
        #: the axes in the corner, made when first shown
        self.orientation_axes: vtkCameraOrientationWidget | None = None
        #: the legend of the field shown, under the canvas
        self.legend = QColorLegend()
        self.legend.setVisible(False)
        layout.insertWidget(layout.indexOf(self.canvas) + 1, self.legend)
        self._show_background()

    def _set_up_drawing(self) -> None:
        """Let VTK draw see-through cells, and light the mesh with one lamp."""
        render_window = self.canvas.render_window
        # see-through cells drawn in any order: VTK peels the layers of depth
        render_window.SetAlphaBitPlanes(1)
        render_window.SetMultiSamples(0)
        self.renderer.UseDepthPeelingOn()
        light = vtkLight()
        light.SetLightTypeToCameraLight()
        light.SetPosition(MESH_LIGHT_POSITION)
        light.SetFocalPoint(0.0, 0.0, 0.0)
        self.renderer.AddLight(light)  # in place of VTK's light on the camera

    def show_mesh(  # noqa: PLR0913 (the view's fields that the drawing is made of)
        self,
        mesh: Mesh | None,
        groups: list[str],
        other_cells: OtherCells,
        coloring: FieldColoring | None = None,
        scale: ColorScale | None = None,
        displacement: NDArray[Any] | None = None,
        deformation_scale: float = 1.0,
    ) -> None:
        """Show `mesh`, or its `groups` each in its color and the other cells as `other_cells`.

        With `coloring`, the mesh or its groups take the colors of `scale` at the field's
        positions instead. With `displacement`, each point moves by its row of it times
        `deformation_scale`.
        """
        self.hover_label.rest_again()
        shown = (mesh, tuple(groups), other_cells, coloring)
        kept = self._shown
        same_displacement = displacement is self._deformation[0]
        if not same_displacement or deformation_scale != self._deformation[1]:
            self._picked = None  # the points move; other surfaces: `_surfaces_of`
        self._deformation = (displacement, deformation_scale)
        # the mesh by identity: a mesh has no equality
        if (
            shown[0] is kept[0]
            and _same_positions(coloring, kept[3])
            and shown[1:3] == kept[1:3]
            and same_displacement
        ):
            # the surfaces of a large mesh take long to make again: only the colors, or the
            # scale of the deformation, change
            self._shown = shown
            if self.lookup_table is not None and scale is not None:
                _fill_table(self.lookup_table, scale)
            for warp in self._warps:
                warp.SetScaleFactor(deformation_scale)
            self._show_undeformed()
            self._show_all_depths()
            return
        self._shown = shown
        for actor in self.actors:
            self.renderer.RemoveActor(actor)
        self.actors, self._colors, self._warps = [], [], []
        self.lookup_table = None
        if coloring is not None and scale is not None:
            self.lookup_table = vtkLookupTable()
            _fill_table(self.lookup_table, scale)
        if mesh is None:
            self._surfaces = self._picked = None  # let go of a mesh that no longer shows
        else:
            self._add_actors(mesh, groups, other_cells, coloring)
        self._show_undeformed()
        self._show_all_depths()

    def _show_all_depths(self) -> None:
        """Draw again, from the camera's nearest point to its farthest: they may have moved.

        The camera of the app or the user stays, and cuts what leaves its clipping range.
        """
        self.renderer.ResetCameraClippingRange()
        self.canvas.update()

    def set_undeformed(self, undeformed: UndeformedEdges | UndeformedSurface | None) -> None:
        """Draw the mesh before its deformation in grey too, as `undeformed` says, or not."""
        self.undeformed.look = undeformed
        self._show_undeformed()
        self._show_all_depths()

    def _show_undeformed(self) -> None:
        """Draw the surfaces of the mesh or its groups where they are without the deformation."""
        displacement, scale = self._deformation
        drawn = [] if self._surfaces is None or displacement is None else self._surfaces[2]
        self.undeformed.show(
            [surface for surface, index in drawn if index is not None], is_moved=scale != 0
        )
        self._style_undeformed()

    def _style_undeformed(self, scale: int = 1) -> None:
        """Give the mesh before its deformation its look, its lines `scale` times as wide."""
        grey = MESH_OTHER_GREY[self._is_dark()]
        self.undeformed.style(grey, self._edge_width * scale, MESH_LINE_WIDTH * scale)

    def _add_actors(
        self,
        mesh: Mesh,
        groups: list[str],
        other_cells: OtherCells,
        coloring: FieldColoring | None,
    ) -> None:
        """Add the actors of `mesh`, or of its `groups` and of the other cells."""
        field = coloring if self.lookup_table is not None else None
        for surface, index in self._surfaces_of(mesh, groups, other_cells):
            shown = _put_values(surface, None if index is None else field, self._deformation[0])
            self._add_actor(shown, index, other_cells)

    def _surfaces_of(
        self, mesh: Mesh, groups: list[str], other_cells: OtherCells
    ) -> list[tuple[vtkPolyData, int | None]]:
        """Get the surfaces drawn, each with its color's index, or None for the other cells.

        The last ones made are kept: they take long to make, and a change of field, of its
        range, of the deformation, or a mesh that differs by its fields alone, keeps them.
        """
        cells = (tuple(groups), other_cells is OtherCells.HIDDEN)
        kept = self._surfaces
        if kept is not None and kept[1] == cells and has_same_cells(kept[0], mesh):
            self._surfaces = (mesh, cells, kept[2])  # lets go of the mesh before
            return kept[2]
        parts = [mesh.group_cells([name]) for name in groups] or [np.arange(mesh.cell_count)]
        drawn: list[tuple[vtkPolyData, int | None]] = [
            (_surface(mesh, part), index) for index, part in enumerate(mesh_faces(mesh, parts))
        ]
        if len(groups) > 0 and other_cells is not OtherCells.HIDDEN:
            numbers = cells_outside(mesh, groups)
            if len(numbers) > 0:
                # apart from the groups' surfaces, which come forward of it (`_GROUP_OFFSET`)
                (others,) = mesh_faces(mesh, [numbers])
                drawn.append((_surface(mesh, others), None))
        self._surfaces = (mesh, cells, drawn)
        self._picked = None
        return drawn

    def set_canvas_height(self, height: int) -> None:
        """Give the canvas this height, the stretch under it the rest: undo `fill`."""
        self.canvas.setFixedHeight(height)
        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        layout.setStretchFactor(self.canvas, 0)

    def fill(self, minimum_height: int) -> None:
        """Give the canvas all the height the widget gets, at least `minimum_height` pixels."""
        self.canvas.setMinimumHeight(minimum_height)
        self.canvas.setMaximumHeight(_QWIDGETSIZE_MAX)
        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        # ahead of the stretch under it, there for a canvas of a set height
        layout.setStretchFactor(self.canvas, 1)

    def set_edges(self, *, edges: bool) -> None:
        """Draw the cells' edges, or not: the other cells' never."""
        self._edges = edges
        for actor, color in zip(self.actors, self._colors):
            actor.GetProperty().SetEdgeVisibility(edges and color is not None)
        self.canvas.update()

    def set_edge_look(self, width: float, color: str) -> None:
        """Draw the cells' edges `width` pixels wide, in `color`: line cells keep theirs."""
        self._edge_width, self._edge_color = width, color
        for actor in self.actors:
            actor.GetProperty().SetEdgeWidth(width)
            actor.GetProperty().SetEdgeColor(*_rgb(color))
        self._style_undeformed()
        self.canvas.update()

    def set_orientation_axes(self, *, shown: bool) -> None:
        """Show the axes in the top right corner, which turn the camera along a clicked axis."""
        axes = self.orientation_axes
        if axes is None:
            if not shown:
                return
            axes = self.orientation_axes = vtkCameraOrientationWidget()
            axes.SetParentRenderer(self.renderer)
            axes.SetInteractor(self.canvas.interactor)
            # at once: the canvas paints when Qt does, so VTK's frames between would not show
            axes.AnimateOff()
            # a click on an axis, or a drag of the axes: a move of the user's, as the style's
            _observe(axes, vtkCommand.StartInteractionEvent, self._start_axes)
            _observe(axes, vtkCommand.EndInteractionEvent, self._end_axes)
            _style_axes(axes)
        axes.SetEnabled(int(shown))
        self.canvas.update()

    def _add_actor(
        self,
        surface: vtkPolyData,
        color: int | None,
        other_cells: OtherCells = OtherCells.SHOWN,
    ) -> None:
        mesh, coloring = self._shown[0], self._shown[3]
        table = self.lookup_table if color is not None else None
        if (
            table is not None
            and coloring is not None
            and coloring.on is FieldLocation.CORNERS
            and surface.GetNumberOfCells() > 0  # else it has no array of numbers
        ):
            assert mesh is not None  # a coloring has a mesh
            surface = _own_corners(surface, mesh, coloring.positions)
        mapper = vtkPolyDataMapper()
        displacement, deformation_scale = self._deformation
        if displacement is None:
            mapper.SetInputData(surface)
        else:
            # after the surface: a change of the scale moves its points only, not the cells'
            warp = vtkWarpVector()
            warp.SetInputData(surface)
            warp.SetInputArrayToProcess(
                0, 0, 0, vtkDataObject.FIELD_ASSOCIATION_POINTS, _DEFORMATION_ARRAY
            )
            warp.SetScaleFactor(deformation_scale)
            mapper.SetInputConnection(warp.GetOutputPort())
            self._warps.append(warp)
        actor = vtkActor()
        actor.SetMapper(mapper)
        prop = actor.GetProperty()
        prop.SetEdgeColor(*_rgb(self._edge_color))
        # a width of the edges' own: the line cells, a beam, stay as wide
        prop.UseLineWidthForEdgeThicknessOff()
        prop.SetEdgeWidth(self._edge_width)
        prop.SetLineWidth(MESH_LINE_WIDTH)
        prop.SetAmbient(MESH_AMBIENT)
        prop.SetDiffuse(1 - MESH_AMBIENT)
        prop.SetEdgeVisibility(self._edges and color is not None)
        mapper.SetScalarVisibility(table is not None and coloring is not None)
        if table is not None and coloring is not None:
            _map_field(mapper, table, coloring.on)
        if color is None:
            if other_cells is OtherCells.TRANSPARENT:
                prop.SetOpacity(MESH_OTHER_OPACITY)
        else:
            mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(
                _GROUP_OFFSET, _GROUP_OFFSET
            )
        self.renderer.AddActor(actor)
        self.actors.append(actor)
        self._colors.append(color)
        self._color_actor(actor, color)

    def _color_actor(self, actor: vtkActor, color: int | None) -> None:
        is_dark = self._is_dark()
        if self.lookup_table is not None:  # a point or cell without a value: in grey
            self.lookup_table.SetNanColor(*_rgb(MESH_OTHER_GREY[is_dark]), 1.0)
        hex_color = (
            MESH_OTHER_GREY[is_dark] if color is None else series_color(color, is_dark=is_dark)
        )
        actor.GetProperty().SetColor(*_rgb(hex_color))

    def set_camera(self, camera: MeshCamera) -> None:
        """Look at the mesh with `camera`, which stays when the canvas's size changes."""
        self._fit = None
        self._place(camera)

    def set_fit(self, fit: MeshFit) -> None:
        """Look at the mesh from the nearest camera that `fit` gives, again at each new size.

        During a move of the user's, their camera stays: its end sets the view's camera.
        """
        if not self._is_moving:
            self._fit = fit
            self._fit_width()

    def _fit_width(self) -> None:
        if self._fit is not None:
            width, height = self.canvas.width(), self.canvas.height()
            self._place(self._fit.camera(width / height if width > 0 and height > 0 else 1.0))

    def _place(self, camera: MeshCamera) -> None:
        vtk_camera = self.renderer.GetActiveCamera()
        vtk_camera.SetPosition(camera.position)
        vtk_camera.SetFocalPoint(camera.focal_point)
        vtk_camera.SetViewUp(camera.view_up)
        self.renderer.ResetCameraClippingRange()
        self.canvas.update()

    def camera(self) -> MeshCamera:
        """Get the camera that the view looks with."""
        vtk_camera = self.renderer.GetActiveCamera()
        return MeshCamera(
            position=vtk_camera.GetPosition(),
            focal_point=vtk_camera.GetFocalPoint(),
            view_up=vtk_camera.GetViewUp(),
        )

    def image(self) -> QImage:
        """Get the view's image: its title, the mesh at `IMAGE_SCALE` times its size, the legend.

        In a light palette whatever the view's, as a figure for a document. All in this call:
        the screen never shows the light colors.
        """
        # its resolve mask too: an inherited palette is inherited again, and follows changes
        palette = self.palette()
        self.setPalette(QPalette(QColor("white")))
        try:
            return self._composed(self._mesh_pixels())
        finally:
            self.setPalette(palette)

    def _mesh_pixels(self) -> QImage:
        """Draw the mesh at `IMAGE_SCALE` times the canvas's size, and get its pixels.

        VTK draws in its own framebuffer (`VtkCanvas`), which takes the size of the render
        window: VTK's tiles of a larger image draw the same view in each.
        """
        canvas = self.canvas
        render_window = canvas.render_window
        size = render_window.GetSize()
        width, height = canvas.width() * IMAGE_SCALE, canvas.height() * IMAGE_SCALE
        pixels = vtkUnsignedCharArray()
        canvas.makeCurrent()
        state = render_window.GetState()
        state.Reset()
        state.Push()
        state.vtkglDepthFunc(_GL_LEQUAL)
        for actor in self.actors:  # lines and edges as thick as on the screen
            actor.GetProperty().SetLineWidth(MESH_LINE_WIDTH * IMAGE_SCALE)
            actor.GetProperty().SetEdgeWidth(self._edge_width * IMAGE_SCALE)
        self._style_undeformed(IMAGE_SCALE)
        # the axes are a control of the screen, not part of the figure
        axes = None if self.orientation_axes is None else self.orientation_axes.GetDefaultRenderer()
        if axes is not None:
            axes.DrawOff()
        canvas.interactor.UpdateSize(width, height)
        try:
            render_window.Render()
            render_window.GetPixelData(0, 0, width - 1, height - 1, 0, pixels, 0)
        finally:
            canvas.interactor.UpdateSize(*size)
            if axes is not None:
                axes.DrawOn()
            for actor in self.actors:
                actor.GetProperty().SetLineWidth(MESH_LINE_WIDTH)
                actor.GetProperty().SetEdgeWidth(self._edge_width)
            self._style_undeformed()
            state.Pop()
            canvas.doneCurrent()
            canvas.update()
        # OpenGL's rows go up from the bottom
        rows = np.ascontiguousarray(vtk_to_numpy(pixels).reshape(height, width, 3)[::-1])
        return QImage(rows.data, width, height, width * 3, QImage.Format.Format_RGB888).copy()

    def _composed(self, mesh: QImage) -> QImage:
        """Get `mesh` under the title and over the legend, as they show, at the mesh's scale."""
        canvas = self.canvas.geometry()
        top = self.title.y() if not self.title.isHidden() else canvas.top()
        legend = self.legend
        bottom = legend.geometry().bottom() if not legend.isHidden() else canvas.bottom()
        image = QImage(
            self.width() * IMAGE_SCALE,
            (bottom + 1 - top) * IMAGE_SCALE,
            QImage.Format.Format_RGB32,
        )
        image.fill(self.palette().base().color())
        painter = QPainter(image)
        # the texts drawn at the scale, not enlarged pixels
        painter.scale(IMAGE_SCALE, IMAGE_SCALE)
        painter.translate(0, -top)
        for widget in (self.title, legend):
            if not widget.isHidden():
                widget.render(painter, widget.pos())
        painter.drawImage(QRectF(canvas), mesh)
        painter.end()
        return image

    def _click(self, position: QPointF) -> None:
        """Handle a click in place: on the axes in the corner, theirs."""
        if self._is_on_axes(position):
            self.canvas.click_vtk(position)
            return
        hit = self.hit(position)
        if hit is not None:
            self.clicked.emit(hit)

    def _camera_modified(self, _caller: object, _event: str) -> None:
        self.hover_label.rest_again()

    def _tell(self, place: QPointF) -> None:
        """Ask for the text of what the image shows where the pointer rests."""
        hit = None if self._is_on_axes(place) else self.hit(place)
        if hit is not None:
            self.rested.emit(hit)

    def hit(self, position: QPointF) -> MeshHit | None:
        """Find what the image shows at a position of the canvas; None beside the mesh.

        The see-through cells only where nothing opaque stands behind them: the user sees
        through them.
        """
        surfaces, ray = self._pick_surfaces(), self._ray(position)
        others = self._shown[2]
        see_through = [
            surface
            for surface in surfaces
            if surface.color is None and others is OtherCells.TRANSPARENT
        ]
        opaque = [surface for surface in surfaces if surface not in see_through]
        found = _nearest(opaque, ray) or _nearest(see_through, ray)
        if found is None:
            return None
        return found.surface.hit(found.cell, ray._replace(toward=found.toward).at(found.depth))

    def _pick_surfaces(self) -> list[_PickSurface]:
        """Get the surfaces drawn as `hit` searches them, made at the first search of an image."""
        if self._picked is None:
            drawn = [] if self._surfaces is None else self._surfaces[2]
            self._picked = [
                _PickSurface(surface, color, *self._deformation)
                for surface, color in drawn
                if surface.GetNumberOfCells() > 0
            ]
        return self._picked

    def _ray(self, position: QPointF) -> _Ray:
        camera = self.renderer.GetActiveCamera()
        start = np.array(camera.GetPosition())
        sight = np.array(camera.GetDirectionOfProjection())
        right = np.cross(sight, camera.GetViewUp())
        right /= np.linalg.norm(right)
        up = np.cross(right, sight)
        width, height = self.canvas.width(), self.canvas.height()
        pixel = 2 * math.tan(math.radians(camera.GetViewAngle() / 2)) / height
        across, upward = position.x() - width / 2, height / 2 - position.y()
        toward = sight + across * pixel * right + upward * pixel * up
        return _Ray(start, toward, np.stack([sight, right, up]), *camera.GetClippingRange(), pixel)

    def _is_on_axes(self, position: QPointF) -> bool:
        axes = self.orientation_axes
        if axes is None or not axes.GetEnabled():
            return False
        x, y = self.canvas.vtk_position(position)
        state = axes.GetRepresentation().ComputeInteractionState(x, y, 0)
        return bool(state != vtkCameraOrientationRepresentation.InteractionStateType.Outside)

    def _start_axes(self, caller: object, event: str) -> None:
        camera = self.renderer.GetActiveCamera()
        self._axes_start = (camera.GetFocalPoint(), camera.GetDistance())
        self._start_interaction(caller, event)

    def _end_axes(self, caller: object, event: str) -> None:
        # VTK's axes fit the camera to the mesh after a click, as the camera of a whole sphere
        # around it: the camera looks from the axis, as far from the same point as before, as on
        # the web
        focal_point, distance = self._axes_start
        camera = self.renderer.GetActiveCamera()
        direction = camera.GetDirectionOfProjection()
        camera.SetFocalPoint(focal_point)
        camera.SetPosition(*(f - d * distance for f, d in zip(focal_point, direction)))
        self.renderer.ResetCameraClippingRange()
        self._end_interaction(caller, event)

    def _start_interaction(self, _caller: object, _event: str) -> None:
        # each move of the user's starts so, the wheel's too: their camera stays, at any size,
        # also while they move it
        self._fit = None
        self._is_moving = True

    def _end_interaction(self, _caller: object, _event: str) -> None:
        self._is_moving = False
        if self.canvas.isEnabled() and self.canvas.isVisible():
            self.camera_moved.emit()
        else:
            # the view was disabled or hidden during the move: the app's camera wins, as on the web
            self.put_camera_back()

    def _is_dark(self) -> bool:
        return self.palette().base().color().lightness() < _LIGHT

    def _show_background(self) -> None:
        color = self.palette().base().color()
        self.renderer.SetBackground(color.redF(), color.greenF(), color.blueF())

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # other changes come, or not, as each platform sends them: Xvfb sent none
        if event.type() == QEvent.Type.PaletteChange:  # pragma: no branch
            # a group's color follows the background
            self._show_background()
            for actor, color in zip(self.actors, self._colors):
                self._color_actor(actor, color)
            self._style_undeformed()
            self.canvas.update()
