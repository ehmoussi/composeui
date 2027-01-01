"""Tests of the Qt mesh view: VTK's canvas with a display, the description without, a legend."""

from __future__ import annotations

import gc
import itertools
import logging
import math
import sys
import weakref
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, Union

import attrs
import pytest
from qtpy.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from qtpy.QtGui import (
    QColor,
    QFocusEvent,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QOpenGLContext,
    QPalette,
    QSurfaceFormat,
    QWheelEvent,
)
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QFileDialog, QToolButton, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core._views.meshes import (
    MESH_AXIS_COLORS,
    MESH_LINE_WIDTH,
    MESH_OTHER_GREY,
    MESH_REST_DELAY,
    mesh_fit,
)
from composeui.core.chartcolors import series_color
from composeui.core.colorscale import ColorScale
from composeui.core.registry import RendererType
from composeui.core.view import (
    FILL,
    CameraPreset,
    CameraSide,
    CellType,
    FieldLocation,
    Fill,
    LabelView,
    MainView,
    Mesh,
    MeshCamera,
    MeshField,
    MeshPick,
    MeshView,
    OtherCells,
    PageView,
    QtWindow,
    Router,
    UndeformedEdges,
    UndeformedSurface,
    View,
    child,
    define_view,
)
from composeui.qtcore._renderers.graphics import (
    _OPENGL_PLATFORMS,
    QMeshDescription,
    prepare_opengl,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from tests.meshlight import iso_shares
from tests.meshpicks import PICK_CASES, TEXT_CASES, PickCase, on_screen
from tests.packages import install_package
from tests.skinnedmesh import skinned_cubes

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from pathlib import Path

    from pytestqt.qtbot import QtBot


@define_view
class _MeshMainView(MainView):
    mesh: MeshView = child(MeshView, title="Beam", description="Two cubes side by side")


#: a hexahedron's corners, in VTK's order: z, y and the side in x of each
_HEXAHEDRON = [
    (0, 0, 0),
    (0, 0, 1),
    (0, 1, 1),
    (0, 1, 0),
    (1, 0, 0),
    (1, 0, 1),
    (1, 1, 1),
    (1, 1, 0),
]


def _two_cubes() -> Mesh:
    """Get two unit cubes along x, the left one in the group "left", the other in "right"."""
    points = [[x, y, z] for x in (0, 1, 2) for y in (0, 1) for z in (0, 1)]

    def cube(x: int) -> list[int]:
        def index(dx: int, y: int, z: int) -> int:
            return (x + dx) * 4 + y * 2 + z

        return [index(dx, y, z) for z, y, dx in _HEXAHEDRON]

    return Mesh(points, {CellType.HEXAHEDRON: [cube(0), cube(1)]}, {"left": [0], "right": [1]})


def _fielded_cubes() -> Mesh:
    """Get `_two_cubes`, a displacement along x on its points and its cells' numbers.

    And on the cells' corners, each cell's number times 100 plus the corner's point.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's)

    cubes = _two_cubes()
    x = [point[0] for point in cubes.points.tolist()]
    corners = [
        100 * cell + point
        for cell, points in enumerate(cubes.cells[CellType.HEXAHEDRON].tolist())
        for point in points
    ]
    return Mesh(
        cubes.points,
        cubes.cells,
        {name: list(numbers) for name, numbers in cubes.groups.items()},
        {
            "Displacement": MeshField(
                np.array([[value, 0] for value in x], "float32"), on=FieldLocation.POINTS
            ),
            "Cell": MeshField([0, 1], on=FieldLocation.CELLS),
            "Corner": MeshField(corners, on=FieldLocation.CORNERS),
        },
    )


def _shows_vtk() -> bool:
    """Tell whether VTK draws here: in a window of these Qt platforms only (`_mesh_renderer`)."""
    platform = QGuiApplication.platformName()  # once Qt has its application: pytest-qt's
    return platform in _OPENGL_PLATFORMS and find_spec("vtkmodules") is not None


@pytest.fixture
def vtk_shown(qapp: QApplication) -> None:
    """Skip the test where VTK can't draw: without a display, as with `make test`."""
    del qapp  # what makes the platform known
    if not _shows_vtk():
        # ty reads no parameter in pytest.skip, which a decorator wraps
        pytest.skip("VTK draws only in an OpenGL window: not on Qt's offscreen platform")  # ty: ignore[too-many-positional-arguments]


def test_a_mesh_view_shows_its_description_where_vtk_cannot_draw(
    qtbot: QtBot, caplog: pytest.LogCaptureFixture
) -> None:
    if _shows_vtk():
        pytest.skip("VTK draws the mesh on this platform")  # ty: ignore[too-many-positional-arguments]
    view = _MeshMainView()
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"):
        view.mesh.render(RendererType.QT)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMeshDescription)
    qtbot.addWidget(widget)
    assert "Qt shows the mesh view's description" in caplog.text
    view.mesh.mesh = _two_cubes()
    view.mesh.shown_groups = ["left"]
    view.mesh.camera = MeshCamera(position=(1, 1, 5), focal_point=(1, 1, 0), view_up=(0, 1, 0))
    view.mesh.renderer.render()  # again, as a page shown again does: the same widget
    assert view.mesh.renderer.qt_object is widget


def test_a_mesh_view_names_its_field_and_its_range_in_a_legend_where_vtk_cannot_draw(
    qtbot: QtBot,
) -> None:
    if _shows_vtk():
        pytest.skip("VTK draws the mesh on this platform")  # ty: ignore[too-many-positional-arguments]
    view = _MeshMainView()
    view.mesh.mesh = _fielded_cubes()
    view.mesh.render(RendererType.QT)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMeshDescription)
    qtbot.addWidget(widget)
    assert widget.legend.isHidden()
    view.mesh.shown_field = "Displacement"
    assert not widget.legend.isHidden()
    assert widget.legend.title.text() == "Displacement (Magnitude)"
    marks = widget.legend.bar.marks
    assert (marks[0][1], marks[-1][1]) == ("0", "2")
    assert widget.legend.bar.stops == view.mesh.color_scale.stops()
    view.mesh.magnitude_text = "Norm"
    assert widget.legend.title.text() == "Displacement (Norm)"
    view.mesh.shown_component = 0
    view.mesh.field_range = (-10, 10)
    view.mesh.color_scale = ColorScale.diverging()
    assert widget.legend.title.text() == "Displacement (X)"
    marks = widget.legend.bar.marks
    assert (marks[0][1], marks[-1][1]) == ("-10", "10")
    view.mesh.value_format = "{:.1f}"
    marks = widget.legend.bar.marks
    assert (marks[0][1], marks[-1][1]) == ("-10.0", "10.0")
    view.mesh.field_range = (-20, 20)  # a new range keeps the format
    assert widget.legend.bar.marks[-1][1] == "20.0"
    assert widget.legend.bar.stops == ColorScale.diverging().stops()
    view.mesh.shown_component = 2  # past the last: the cells in grey, no legend
    assert widget.legend.isHidden()
    view.mesh.shown_component = None
    view.mesh.shown_field = None
    assert widget.legend.isHidden()


@define_view
class _HomePage(PageView):
    route = "home"
    text: LabelView = child(LabelView, text="Home")


@define_view
class _MeshPage(PageView):
    route = "mesh"
    mesh: MeshView = child(MeshView, title="Beam")


@define_view
class _MeshPages(Router):
    home: _HomePage = attrs.Factory(_HomePage)
    meshes: _MeshPage = attrs.Factory(_MeshPage)


@define_view
class _PagedMeshMainView(MainView):
    pages: _MeshPages = attrs.Factory(_MeshPages)


def test_a_window_keeps_its_native_window_when_a_page_first_shows_a_mesh(qtbot: QtBot) -> None:
    # a page is built when first shown: its mesh's OpenGL canvas would come into a window
    # already shown, which Qt makes again, elsewhere. Without VTK, the window draws as before
    view = _PagedMeshMainView()
    view.pages.meshes.mesh.mesh = _two_cubes()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.resize(500, 450)
    window.show()
    qtbot.waitExposed(window)
    native = window.winId()
    view.pages.navigate("mesh")
    assert isinstance(view.pages.meshes.mesh.renderer, QtWidgetRenderer)
    mesh = view.pages.meshes.mesh.renderer.qt_object
    assert isinstance(mesh, QWidget)
    qtbot.waitUntil(mesh.isVisible)
    qtbot.waitExposed(window)
    assert window.winId() == native


#: a package's view, which Qt's own OpenGL widget draws, without VTK
_CANVAS_RENDERERS = """
from qtpy.QtOpenGLWidgets import QOpenGLWidget

from composeui.qtcore.qtrenderer import QtWidgetRenderer


class CanvasRenderer(QtWidgetRenderer):
    needs_opengl = True

    def render(self):
        self._rendered_object = QOpenGLWidget()
        self._rendered_object.setMinimumSize(200, 200)  # Qt draws no empty widget


RENDERERS = {"fake_widgets.canvas": CanvasRenderer}
"""


@define_view(renderer_key="fake_widgets.canvas")
class _CanvasView(View):
    pass


@define_view
class _CanvasPage(PageView):
    route = "canvas"
    canvas: _CanvasView = child(_CanvasView)


@define_view
class _CanvasPages(Router):
    home: _HomePage = child(_HomePage)
    canvas: _CanvasPage = child(_CanvasPage)


@define_view
class _PagedCanvasMainView(MainView):
    pages: _CanvasPages = child(_CanvasPages)


@pytest.mark.usefixtures("packages")
def test_a_window_keeps_its_native_window_when_a_page_first_shows_a_package_s_opengl_view(
    qtbot: QtBot, tmp_path: Path
) -> None:
    # the package needs no VTK: its view alone makes the window's surface OpenGL
    if QGuiApplication.platformName() not in _OPENGL_PLATFORMS:
        pytest.skip("Qt has no OpenGL widget on this platform")  # ty: ignore[too-many-positional-arguments]
    entry_point = "qt = fake_widgets:RENDERERS"
    install_package(tmp_path, "fake-widgets", entry_point, {"fake_widgets": _CANVAS_RENDERERS})
    sys.path.insert(0, str(tmp_path))
    view = _PagedCanvasMainView()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    native = window.winId()

    view.pages.navigate("canvas")

    assert isinstance(view.pages.canvas.canvas.renderer, QtWidgetRenderer)
    canvas = view.pages.canvas.canvas.renderer.qt_object
    assert isinstance(canvas, QOpenGLWidget)
    qtbot.waitUntil(canvas.isValid)  # Qt gave it its OpenGL context
    assert window.winId() == native


@define_view
class _CanvasThenMeshPages(Router):
    canvas: _CanvasPage = child(_CanvasPage)
    meshes: _MeshPage = child(_MeshPage)


@define_view
class _CanvasThenMeshMainView(MainView):
    pages: _CanvasThenMeshPages = child(_CanvasThenMeshPages)


@pytest.fixture
def default_format() -> Iterator[None]:
    """Start from Qt's own default OpenGL format, which the other tests' meshes changed."""
    before = QSurfaceFormat.defaultFormat()
    QSurfaceFormat.setDefaultFormat(QSurfaceFormat())
    yield
    QSurfaceFormat.setDefaultFormat(before)


@pytest.mark.usefixtures("vtk_shown", "packages", "default_format")
def test_a_package_s_opengl_view_shares_its_window_with_a_mesh_on_a_later_page(
    qtbot: QtBot, tmp_path: Path
) -> None:
    # macOS shows a widget only in a window of its OpenGL profile, which a mesh sets
    entry_point = "qt = fake_widgets:RENDERERS"
    install_package(tmp_path, "fake-widgets", entry_point, {"fake_widgets": _CANVAS_RENDERERS})
    sys.path.insert(0, str(tmp_path))
    view = _CanvasThenMeshMainView()
    view.pages.meshes.mesh.mesh = _two_cubes()
    prepare_opengl(view)  # as the app does as it starts
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.show()
    assert isinstance(view.pages.canvas.canvas.renderer, QtWidgetRenderer)
    canvas = view.pages.canvas.canvas.renderer.qt_object
    assert isinstance(canvas, QOpenGLWidget)
    qtbot.waitUntil(canvas.isValid)
    core = QSurfaceFormat.OpenGLContextProfile.CoreProfile
    assert canvas.format().profile() == core

    view.pages.navigate("mesh")

    assert isinstance(view.pages.meshes.mesh.renderer, QtWidgetRenderer)
    box = view.pages.meshes.mesh.renderer.qt_object
    assert isinstance(box, QWidget)
    mesh = box.findChild(QOpenGLWidget)
    assert isinstance(mesh, QOpenGLWidget)
    qtbot.waitUntil(mesh.isValid)
    image = mesh.grabFramebuffer()
    assert image.pixelColor(image.rect().center()) != image.pixelColor(0, 0)  # the cubes


@define_view(renderer_key="fake_widgets.mesh")
class _PackageMeshView(MeshView):
    pass


@define_view
class _PackageMeshMainView(MainView):
    mesh: MeshView = child(MeshView)
    package_mesh: _PackageMeshView = child(_PackageMeshView)


@pytest.mark.usefixtures("vtk_shown", "packages", "default_format")
def test_a_package_that_extends_the_mesh_view_loads_before_the_first_widget(tmp_path: Path) -> None:
    entry_point = "qt = fake_widgets:RENDERERS"
    install_package(tmp_path, "fake-widgets", entry_point, {"fake_widgets": "RENDERERS = {}"})
    sys.path.insert(0, str(tmp_path))

    prepare_opengl(_PackageMeshMainView())

    assert "fake_widgets" in sys.modules


def _shown_mesh(qtbot: QtBot, mesh: MeshView | None = None) -> tuple[_MeshMainView, Any]:
    from composeui.qtcore.widgets.qmesh import QMesh  # noqa: PLC0415 (VTK, with a display only)

    if mesh is None:
        view = _MeshMainView()
        view.mesh.mesh = _two_cubes()
    else:
        view = _MeshMainView(mesh=mesh)
    view.mesh.render(RendererType.QT)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMesh)
    qtbot.addWidget(widget)
    widget.resize(500, 450)
    widget.show()
    qtbot.waitExposed(widget)
    return view, widget


@define_view
class _FilledMeshMainView(MainView):
    mesh: MeshView = attrs.field(
        factory=lambda: MeshView(title="Beam", height=200), metadata={FILL: True}
    )


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_that_fills_takes_the_window_s_spare_height_past_its_own(
    qtbot: QtBot,
) -> None:
    from composeui.qtcore.widgets.qmesh import QMesh  # noqa: PLC0415 (VTK, with a display only)

    view = _FilledMeshMainView()
    view.mesh.mesh = _two_cubes()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.resize(800, 700)
    window.show()
    qtbot.waitExposed(window)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMesh)

    qtbot.waitUntil(lambda: widget.canvas.height() > 400)  # past its 200 and the default 400

    view.mesh.height = 300
    assert widget.canvas.height() > 400


@define_view
class _LeastMeshMainView(MainView):
    qt = QtWindow(minimum_size=(720, 100))
    mesh: MeshView = attrs.field(
        factory=lambda: MeshView(title="Beam", can_enlarge=True),
        metadata={FILL: Fill(minimum_height=600)},
    )


@define_view
class _SmallMeshMainView(MainView):
    qt = QtWindow(minimum_size=(720, 100))
    mesh: MeshView = attrs.field(
        factory=lambda: MeshView(title="Beam"), metadata={FILL: Fill(minimum_height=150)}
    )


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_fills_with_the_app_s_least_height_not_its_canvas_s(qtbot: QtBot) -> None:
    tall, small = _LeastMeshMainView(), _SmallMeshMainView()
    widgets: list[QWidget] = []
    for view in (tall, small):
        view.mesh.mesh = _two_cubes()
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        window = view.renderer.qt_object
        assert isinstance(window, QWidget)
        qtbot.addWidget(window)
        window.resize(800, 300)
        window.show()
        qtbot.waitExposed(window)
        assert isinstance(view.mesh.renderer, QtWidgetRenderer)
        widget = view.mesh.renderer.qt_object
        assert isinstance(widget, QWidget)
        widgets.append(widget)

    qtbot.waitUntil(lambda: widgets[0].height() == 600)
    # under the 256 pixels that its canvas alone has at least without a `Fill`
    small_window = widgets[1].window()
    small_window.resize(800, 220)
    qtbot.waitUntil(lambda: widgets[1].height() < 220)

    # enlarged, it fits the window, then takes its least height again
    (button,) = [
        button
        for button in widgets[0].findChildren(QToolButton)
        if button.accessibleName() == "Enlarge"
    ]
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widgets[0].height() <= 300)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widgets[0].height() == 600)


#: a note of 12 lines under the mesh: the room that an enlarged mesh that fills takes
_NOTE = "\n".join(f"Note {index}" for index in range(12))


@define_view
class _EnlargedMeshMainView(MainView):
    mesh: MeshView = child(MeshView, title="Beam", height=200, can_enlarge=True)
    note: LabelView = child(LabelView, text=_NOTE)


@define_view
class _EnlargedFilledMeshMainView(MainView):
    mesh: MeshView = attrs.field(
        factory=lambda: MeshView(title="Beam", height=200, can_enlarge=True),
        metadata={FILL: True},
    )
    note: LabelView = child(LabelView, text=_NOTE)


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("fills", [False, True], ids=["own height", "fills"])
def test_an_enlarged_mesh_view_takes_the_window_then_its_height_again(
    qtbot: QtBot, fills: bool
) -> None:
    from composeui.qtcore.widgets.qmesh import QMesh  # noqa: PLC0415 (VTK, with a display only)

    view = _EnlargedFilledMeshMainView() if fills else _EnlargedMeshMainView()
    view.mesh.mesh = _two_cubes()
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    window = view.renderer.qt_object
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    # within the screen: macOS shrinks a taller window once shown, after the test measures
    screen = window.screen().availableGeometry().height()
    window.resize(800, min(700, screen - 60))  # its title bar too
    window.show()
    qtbot.waitExposed(window)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMesh)
    assert isinstance(view.note.renderer, QtWidgetRenderer)
    note = view.note.renderer.qt_object
    assert isinstance(note, QWidget)
    (button,) = [
        button
        for button in widget.findChildren(QToolButton)
        if button.accessibleName() == "Enlarge"
    ]
    # past the 256 pixels that a filling canvas has at least: laid out in the window's height
    qtbot.waitUntil(
        lambda: widget.canvas.height() > 256 if fills else widget.canvas.height() >= 200
    )
    own = widget.canvas.height()
    minimum = window.minimumSizeHint().height()

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widget.canvas.height() > own)
    assert not note.isVisible()
    enlarged = widget.canvas.height()
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    def restored() -> None:
        heights = (widget.canvas.height(), own, enlarged, window.height())
        assert widget.canvas.height() == own, heights  # the heights, if macOS fails it

    qtbot.waitUntil(restored)
    assert note.isVisible()
    # the window can shrink as before: not a canvas held at its enlarged height
    assert window.minimumSizeHint().height() == minimum


def _actor_faces_and_colors(widget: Any) -> list[tuple[int, tuple[float, ...]]]:
    """Get the count of faces each actor draws, and its color."""
    return [(faces, color) for faces, color, _opacity in _actors(widget)]


def _actors(widget: Any) -> list[tuple[int, tuple[float, ...], float]]:
    """Get the count of faces each actor draws, its color and its opacity."""
    shown = []
    for actor in widget.actors:
        actor.GetMapper().Update()
        prop = actor.GetProperty()
        color = tuple(round(part, 3) for part in prop.GetColor())
        faces = actor.GetMapper().GetInput().GetNumberOfCells()
        shown.append((faces, color, round(prop.GetOpacity(), 3)))
    return shown


def _is_grey(color: tuple[float, ...]) -> bool:
    return len(set(color)) == 1


def _rgb(color: str) -> tuple[float, ...]:
    return tuple(round(int(color[i : i + 2], 16) / 255, 3) for i in (1, 3, 5))


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_draws_the_surface_of_the_mesh_or_of_its_groups(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    is_dark = widget.palette().base().color().lightness() < 128
    assert widget.title.text() == "Beam"
    assert widget.canvas.accessibleName() == "Beam"
    assert widget.canvas.accessibleDescription() == "Two cubes side by side"
    assert widget.canvas.height() == 400
    # two cubes show 10 outer faces: the one they share is inside
    assert _actor_faces_and_colors(widget) == [(10, _rgb(series_color(0, is_dark=is_dark)))]
    assert widget.actors[0].GetProperty().GetEdgeVisibility()

    view.mesh.shown_groups = ["right", "left", "missing"]
    assert _actor_faces_and_colors(widget) == [
        (6, _rgb(series_color(0, is_dark=is_dark))),
        (6, _rgb(series_color(1, is_dark=is_dark))),
        (0, _rgb(series_color(2, is_dark=is_dark))),
    ]
    # the other cells, in grey, without edges: see-through by default, else opaque or left out
    view.mesh.shown_groups = ["left"]
    group, other = _actors(widget)
    assert group == (6, _rgb(series_color(0, is_dark=is_dark)), 1)
    assert other[0] == 6
    assert _is_grey(other[1])
    assert other[2] < 0.5
    assert [actor.GetProperty().GetEdgeVisibility() for actor in widget.actors] == [1, 0]
    view.mesh.other_cells = OtherCells.SHOWN
    assert [opacity for _faces, _color, opacity in _actors(widget)] == [1, 1]
    view.mesh.other_cells = OtherCells.HIDDEN
    assert _actor_faces_and_colors(widget) == [(6, _rgb(series_color(0, is_dark=is_dark)))]
    view.mesh.other_cells = OtherCells.SHOWN
    view.mesh.edges = False
    assert not any(actor.GetProperty().GetEdgeVisibility() for actor in widget.actors)
    view.mesh.shown_groups = ["right"]  # the groups drawn again keep the edges off
    assert not any(actor.GetProperty().GetEdgeVisibility() for actor in widget.actors)
    view.mesh.edges = True
    assert [actor.GetProperty().GetEdgeVisibility() for actor in widget.actors] == [1, 0]
    view.mesh.shown_groups = []
    view.mesh.mesh = Mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], {CellType.TRIANGLE: [[0, 1, 2]]})
    assert _actor_faces_and_colors(widget) == [(1, _rgb(series_color(0, is_dark=is_dark)))]
    view.mesh.mesh = None
    assert widget.actors == []
    view.mesh.height = 300
    assert widget.canvas.height() == 300
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    view.mesh.renderer.render()  # again, as a page shown again does: the same widget
    assert view.mesh.renderer.qt_object is widget


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_draws_its_edges_as_wide_and_in_the_color_it_sets_but_not_its_lines(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    # a square on the left, its edges drawn, and a beam on the right, a line cell
    points = [[0.0, 0, 0], [1.0, 0, 0], [1.0, 1, 0], [0.0, 1, 0], [2.0, 0.5, 0], [3.0, 0.5, 0]]
    cells = {CellType.QUAD: [[0, 1, 2, 3]], CellType.LINE: [[4, 5]]}
    view.mesh.mesh = Mesh(points, cells)
    view.mesh.edge_color = "#ff0000"

    def edge_pixels(width: float) -> int:
        """Get the count of pixels that the red edges tint, at `width`."""
        view.mesh.edge_width = width
        image = widget.canvas.grabFramebuffer()
        # the edges' red blended with the blue face, more red than blue: not in grey edges
        return sum(
            1
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).red() > image.pixelColor(x, y).blue()
        )

    thin = edge_pixels(1)
    assert thin > 0
    assert edge_pixels(6) > 2 * thin
    # the beam as wide as before: Mesa's OpenGL draws any line one pixel wide, so not in pixels
    assert [actor.GetProperty().GetLineWidth() for actor in widget.actors] == [MESH_LINE_WIDTH]


def _fitted(view: MeshView, widget: Any) -> MeshCamera:
    """Get the camera that fits the cells that `view` draws in its canvas, at the canvas's width."""
    side = view.camera if isinstance(view.camera, CameraPreset) else None
    fit = mesh_fit(view.mesh, view.shown_groups, view.other_cells, side)
    return fit.camera(widget.canvas.width() / widget.canvas.height())


def _same_camera(camera: MeshCamera, other: MeshCamera) -> bool:
    return (
        camera.position == pytest.approx(other.position)
        and camera.focal_point == pytest.approx(other.focal_point)
        and camera.view_up == pytest.approx(other.view_up)
    )


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_fits_the_mesh_until_its_camera_is_set(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | CameraPreset | CameraSide | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    fitted = _fitted(view.mesh, widget)
    assert _same_camera(widget.camera(), fitted)

    camera = MeshCamera(position=(1, 0.5, 8), focal_point=(1, 0.5, 0.5), view_up=(0, 1, 0))
    view.mesh.camera = camera
    assert widget.camera().position == pytest.approx(camera.position)
    assert widget.camera().view_up == pytest.approx(camera.view_up)
    view.mesh.shown_groups = ["right"]
    view.mesh.other_cells = OtherCells.HIDDEN
    view.mesh.mesh = Mesh([[10, 10, 10], [11, 10, 10]], {CellType.LINE: [[0, 1]]})
    assert widget.camera().position == pytest.approx(camera.position)
    view.mesh.shown_groups = []
    view.mesh.camera = None
    assert widget.camera().focal_point == pytest.approx((10.5, 10, 10))
    view.mesh.mesh = _two_cubes()
    assert _same_camera(widget.camera(), fitted)
    assert moves == []


@pytest.mark.usefixtures("vtk_shown")
def test_a_fitted_mesh_view_fits_its_new_size_and_cells_until_the_user_moves_it(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    wide = widget.camera()
    widget.resize(250, 450)  # narrower: farther from the two cubes, side by side along x
    qtbot.waitUntil(lambda: widget.canvas.width() < 300)
    assert _same_camera(widget.camera(), _fitted(view.mesh, widget))
    assert _distance(widget.camera()) > _distance(wide)
    view.mesh.shown_groups = ["right"]
    view.mesh.other_cells = OtherCells.HIDDEN
    assert widget.camera().focal_point == pytest.approx((1.5, 0.5, 0.5))
    assert _same_camera(widget.camera(), _fitted(view.mesh, widget))
    view.mesh.camera = CameraPreset.TOP
    top = widget.camera()
    assert (top.focal_point, top.view_up) == (pytest.approx((1.5, 0.5, 0.5)), (0, 1, 0))
    assert top.position[:2] == pytest.approx((1.5, 0.5))

    # the user's camera stays at another size and with other cells, also while a drag lasts
    center = widget.canvas.rect().center()
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseMove(widget.canvas, center + QPoint(60, 10))
    moved = widget.camera()
    widget.resize(500, 450)
    qtbot.waitUntil(lambda: widget.canvas.width() > 400)
    view.mesh.shown_groups = ["left"]
    view.mesh.camera = CameraPreset.FRONT
    assert _same_camera(widget.camera(), moved)
    qtbot.mouseRelease(widget.canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 10))
    assert view.mesh.camera == widget.camera()
    # the next fit, once the drag is over
    view.mesh.camera = CameraPreset.FRONT
    assert widget.camera().focal_point == pytest.approx((0.5, 0.5, 0.5))
    view.mesh.camera = None
    _wheel(widget.canvas, center, QPoint(0, 120))
    zoomed = widget.camera()
    widget.resize(250, 450)
    qtbot.waitUntil(lambda: widget.canvas.width() < 300)
    assert _same_camera(widget.camera(), zoomed)


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_fits_its_cells_again_from_the_side_the_user_turned_it_to(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    center = widget.canvas.rect().center()
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseMove(widget.canvas, center + QPoint(60, 30))
    qtbot.mouseRelease(widget.canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 30))
    user = view.mesh.camera
    assert isinstance(user, MeshCamera)
    view.mesh.shown_groups = ["right"]
    view.mesh.other_cells = OtherCells.HIDDEN
    assert _same_camera(widget.camera(), user)
    view.mesh.fit_camera()
    fit = mesh_fit(view.mesh.mesh, ["right"], OtherCells.HIDDEN, user.side())
    assert widget.camera().focal_point == pytest.approx((1.5, 0.5, 0.5))
    assert _same_camera(widget.camera(), fit.camera(widget.canvas.width() / widget.canvas.height()))
    # a fit from the user's side: at another width, fitted again
    widget.resize(250, 450)
    qtbot.waitUntil(lambda: widget.canvas.width() < 300)
    assert _same_camera(widget.camera(), fit.camera(widget.canvas.width() / widget.canvas.height()))


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_shades_each_side_of_a_box_by_its_angle_with_the_lamp(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.edges = False
    color = QColor(series_color(0, is_dark=widget.palette().base().color().lightness() < 128))
    image = widget.canvas.grabFramebuffer()
    counts: dict[str, int] = {}
    for x in range(image.width()):
        for y in range(image.height()):
            pixel = image.pixelColor(x, y)
            # the mesh's blue, not the background's grey
            if pixel.blue() > pixel.red() + 40:
                counts[pixel.name()] = counts.get(pixel.name(), 0) + 1
    # the three sides seen from the iso side, each a large share of the mesh
    shades = sorted(counts, key=counts.__getitem__, reverse=True)[:3]
    assert all(counts[shade] > sum(counts.values()) / 10 for shade in shades)
    shares = sorted(QColor(shade).blue() / color.blue() for shade in shades)
    assert shares == pytest.approx(iso_shares(), abs=0.02)


@pytest.mark.usefixtures("vtk_shown")
def test_a_user_who_rotates_or_zooms_the_mesh_sets_the_camera_once_the_move_ends(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | CameraPreset | CameraSide | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    center = widget.canvas.rect().center()
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseMove(widget.canvas, center + QPoint(60, 10))
    assert moves == []
    qtbot.mouseRelease(widget.canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 10))
    assert len(moves) == 1
    assert moves[0] == widget.camera()
    assert not _same_camera(widget.camera(), _fitted(view.mesh, widget))

    # a button that VTK doesn't use, and a scroll sideways: no move
    qtbot.mouseClick(widget.canvas, Qt.MouseButton.BackButton, pos=center)
    _wheel(widget.canvas, center, QPoint(120, 0))
    assert len(moves) == 1
    # the wheel zooms: in, then out, each a move of its own
    distance = _distance(widget.camera())
    _wheel(widget.canvas, center, QPoint(0, 120))
    assert len(moves) == 2
    assert _distance(widget.camera()) < distance
    _wheel(widget.canvas, center, QPoint(0, -120))
    _wheel(widget.canvas, center, QPoint(0, -120))
    assert len(moves) == 4
    assert _distance(widget.camera()) > distance


_FROM_ABOVE = MeshCamera(position=(1, 0.5, 8), focal_point=(1, 0.5, 0.5), view_up=(0, 1, 0))


@define_view
class _FixedCamera(MeshView):
    """The app always looks from the same place."""

    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(
        default=None, converter=lambda camera: None if camera is None else _FROM_ABOVE
    )


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_shows_the_camera_that_the_app_s_converter_gives(qtbot: QtBot) -> None:
    main_view, widget = _shown_mesh(qtbot, _FixedCamera(mesh=_two_cubes()))
    moves: list[None] = []
    main_view.mesh.camera_changed.connect(lambda: moves.append(None))
    center = widget.canvas.rect().center()
    for _ in range(2):  # the second move too, which the app takes back
        _wheel(widget.canvas, center, QPoint(0, 120))
        assert _same_camera(widget.camera(), _FROM_ABOVE)
    assert len(moves) == 1


@pytest.mark.usefixtures("vtk_shown")
def test_a_click_in_place_on_a_mesh_leaves_the_camera_to_the_app(qtbot: QtBot) -> None:
    """The hand's tremble in a click turns nothing, and the app's fit still follows the width."""
    view, widget = _shown_mesh(qtbot)
    moves: list[None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(None))
    fitted = widget.camera()
    center = widget.canvas.rect().center()
    for button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
        qtbot.mousePress(widget.canvas, button, pos=center)
        qtbot.mouseMove(widget.canvas, center + QPoint(1, 1))
        qtbot.mouseRelease(widget.canvas, button, pos=center + QPoint(1, 1))
    assert moves == []
    assert _same_camera(widget.camera(), fitted)
    # the release of a click that VTK never heard of leaves no button down
    _hover(widget.canvas, center + QPoint(60, 10))
    assert _same_camera(widget.camera(), fitted)
    widget.resize(250, 450)
    qtbot.waitUntil(lambda: widget.canvas.width() < 300)
    assert _same_camera(widget.camera(), _fitted(view.mesh, widget))

    # a press that the view's disabling ended is no drag once enabled again
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    view.mesh.is_enabled = False
    view.mesh.is_enabled = True
    _hover(widget.canvas, center + QPoint(60, 10))
    assert moves == []
    # the wheel during a press: a move, and no click
    picks: list[MeshPick] = []
    view.mesh.clicked.connect(picks.append)
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    _wheel(widget.canvas, center, QPoint(0, 120))
    qtbot.mouseRelease(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    assert len(moves) > 0
    assert picks == []


def _place_of(case: PickCase, widget: Any) -> QPoint:
    """Find where the canvas shows the place of `case`."""
    canvas = widget.canvas
    x, y = on_screen(widget.camera(), canvas.width(), canvas.height(), case.target)
    return QPoint(round(x) + case.offset[0], round(y) + case.offset[1])


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("name", list(PICK_CASES))
def test_a_click_on_a_mesh_gives_its_cell_its_point_and_its_groups(qtbot: QtBot, name: str) -> None:
    case = PICK_CASES[name]
    view, widget = _shown_mesh(qtbot, case.view())
    picks: list[MeshPick] = []
    view.mesh.clicked.connect(picks.append)
    qtbot.mouseClick(widget.canvas, Qt.MouseButton.LeftButton, pos=_place_of(case, widget))
    assert picks == ([] if case.expected is None else [case.expected])


@pytest.mark.usefixtures("vtk_shown")
def test_only_a_click_with_the_left_button_or_enter_picks_a_cell(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot, PICK_CASES["face"].view())
    picks: list[int] = []
    view.mesh.clicked.connect(lambda pick: picks.append(pick.cell))
    canvas = widget.canvas
    right = _place_of(PICK_CASES["face"], widget)
    qtbot.mouseClick(canvas, Qt.MouseButton.RightButton, pos=right)
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=right)
    qtbot.mouseMove(canvas, right + QPoint(20, 0))
    qtbot.mouseMove(canvas, right)
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=right)
    # a second button pressed in place: both move the camera
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=right)
    qtbot.mousePress(canvas, Qt.MouseButton.MiddleButton, pos=right)
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=right)
    qtbot.mouseRelease(canvas, Qt.MouseButton.MiddleButton, pos=right)
    qtbot.keyClick(canvas, Qt.Key.Key_Space)
    # Enter held: the keyboard repeats it
    QApplication.sendEvent(
        canvas,
        QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier,
            autorep=True,
        ),
    )
    assert picks == []

    # Enter: the cell at the center, of the mesh shown now and where it is now
    view.mesh.camera = MeshCamera(position=(0.5, -9, 0.5), focal_point=(0.5, 0, 0.5))
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    view.mesh.camera = MeshCamera(position=(1.5, -9, 0.5), focal_point=(1.5, 0, 0.5))
    qtbot.keyClick(canvas, Qt.Key.Key_Enter)
    view.mesh.deformation_scale = 0.2
    view.mesh.deformation = "Shift"
    qtbot.keyClick(canvas, Qt.Key.Key_Enter)
    view.mesh.deformation_scale = 2.0
    qtbot.keyClick(canvas, Qt.Key.Key_Enter)
    view.mesh.mesh = None
    qtbot.keyClick(canvas, Qt.Key.Key_Enter)
    assert picks == [0, 1, 1, 0]


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("field", ["is_enabled", "is_visible"])
def test_no_text_comes_on_a_mesh_that_its_click_disabled_or_hid(qtbot: QtBot, field: str) -> None:
    case = TEXT_CASES["points"].pick()
    view, widget = _hovered_mesh(qtbot, case.view())
    canvas, label = widget.canvas, widget.hover_label
    view.mesh.clicked.connect(lambda: setattr(view.mesh, field, False))
    for by_key in (False, True):
        setattr(view.mesh, field, True)
        qtbot.waitUntil(canvas.isVisible)
        with qtbot.assertNotEmitted(label.rested, wait=round(2000 * MESH_REST_DELAY)):
            if by_key:
                qtbot.keyPress(canvas, Qt.Key.Key_Return)
            else:
                qtbot.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=_place_of(case, widget))
        assert not getattr(view.mesh, field)
        assert label.isHidden()


#: what the desktop's own pointer sends to a window
_POINTER_EVENTS = {
    QEvent.Type.Enter,
    QEvent.Type.Leave,
    QEvent.Type.MouseMove,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseButtonRelease,
    QEvent.Type.MouseButtonDblClick,
    QEvent.Type.Wheel,
}


class _NoDesktopPointer(QObject):
    """Keep the desktop's own pointer from a window: someone can move it during a test.

    The pointer of a test reaches its widget without the window, but for `qtbot.mouseMove` with
    no button held, which moves the desktop's: use `_hover`.
    """

    @override
    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        return event is not None and event.type() in _POINTER_EVENTS


def _hovered_mesh(qtbot: QtBot, mesh: MeshView) -> tuple[_MeshMainView, Any]:
    """Show `mesh` for a test that moves the pointer on it, alone to do so."""
    view, widget = _shown_mesh(qtbot, mesh)
    widget.windowHandle().installEventFilter(_NoDesktopPointer(widget))
    return view, widget


def _rest_text(qtbot: QtBot, widget: Any) -> str:
    """Wait for the text at the pointer, and get it."""
    qtbot.waitUntil(widget.hover_label.isVisible)
    text: str = widget.hover_label.text()
    return text


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("name", [name for name, case in TEXT_CASES.items() if case.on_backends])
def test_a_text_names_the_cell_the_point_and_the_exact_value_where_the_mouse_rests(
    qtbot: QtBot, name: str
) -> None:
    case = TEXT_CASES[name]
    _view, widget = _hovered_mesh(qtbot, case.pick().view())
    _hover(widget.canvas, _place_of(case.pick(), widget))
    assert _rest_text(qtbot, widget) == case.text


@pytest.mark.usefixtures("vtk_shown")
def test_a_move_of_the_pointer_of_the_desktop_takes_no_text_from_a_test(qtbot: QtBot) -> None:
    case = TEXT_CASES["points"]
    _view, widget = _hovered_mesh(qtbot, case.pick().view())
    canvas = widget.canvas
    _hover(canvas, _place_of(case.pick(), widget))
    # beside the mesh, through the window, as the desktop does
    beside = canvas.mapTo(widget, QPoint(3, canvas.height() - 3))
    QTest.mouseMove(widget.windowHandle(), beside)
    assert _rest_text(qtbot, widget) == case.text


@pytest.mark.usefixtures("vtk_shown")
def test_the_text_at_the_mouse_goes_with_each_change_and_comes_back_for_the_new_image(
    qtbot: QtBot,
) -> None:
    case = TEXT_CASES["points"].pick()
    view, widget = _hovered_mesh(qtbot, case.view())
    canvas, label = widget.canvas, widget.hover_label
    place = _place_of(case, widget)
    _hover(canvas, place)
    text = _rest_text(qtbot, widget)
    _hover(canvas, place + QPoint(1, 1))  # a hand's tremble
    assert label.isVisible()

    # each change of the image, or of the words, hides it at once
    changes: list[tuple[Callable[[], object], str]] = [
        (lambda: setattr(view.mesh, "shown_field", "Corner"), "Cell: 1\nPoint: 9\nCorner:"),
        (lambda: setattr(view.mesh, "shown_field", None), "Cell: 1\nPoint: 9"),
        (lambda: setattr(view.mesh, "hover_texts", {"cell": "No. {number}"}), "No. 1"),
        (lambda: _hover_wheel(canvas, place), "No. 1"),
        (lambda: qtbot.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=place), "No. 1"),
    ]
    for change, start in changes:
        change()
        assert not label.isVisible()
        assert _rest_text(qtbot, widget).startswith(start)
    assert text == TEXT_CASES["points"].text

    # an empty dict shows none; nor is there one beside the mesh, nor on the axes
    due: list[object] = []
    widget.rested.connect(due.append)
    view.mesh.hover_texts = {}
    qtbot.waitUntil(lambda: len(due) == 1)
    assert not label.isVisible()
    view.mesh.hover_texts = {"cell": "No. {number}"}
    with qtbot.waitSignal(label.rested):
        _hover(canvas, QPoint(3, canvas.height() - 3))
    assert not label.isVisible()
    # the mesh all over the canvas, behind the axes too
    view.mesh.camera = MeshCamera(position=(1, -1.2, 0.5), focal_point=(1, 0, 0.5))
    corner = QPoint(canvas.width() - 60, 60)
    _hover(canvas, corner)
    assert _rest_text(qtbot, widget) == "No. 1"
    view.mesh.orientation_axes = True
    _hover(canvas, QPoint(3, 3))
    with qtbot.waitSignal(label.rested):
        _hover(canvas, corner)
    assert not label.isVisible()


def _hover_wheel(canvas: QWidget, position: QPoint) -> None:
    """Turn the wheel one step with the pointer at `position`."""
    QApplication.sendEvent(
        canvas,
        QWheelEvent(
            QPointF(position),
            QPointF(canvas.mapToGlobal(position)),
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,  # noqa: FBT003 (Qt's signature)
        ),
    )


@pytest.mark.usefixtures("vtk_shown")
def test_nothing_is_searched_while_the_user_holds_the_mesh_or_once_the_mouse_left(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = TEXT_CASES["points"].pick()
    view, widget = _hovered_mesh(qtbot, case.view())
    canvas, label = widget.canvas, widget.hover_label
    place = _place_of(case, widget)
    searched: list[object] = []
    monkeypatch.setattr(widget, "hit", searched.append)

    def rest() -> None:
        _hover(canvas, QPoint(5, 5))
        _hover(canvas, place)

    ends: list[Callable[[], object]] = [
        lambda: qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=place),
        lambda: canvas.leaveEvent(QEvent(QEvent.Type.Leave)),
        lambda: setattr(view.mesh, "is_enabled", False),
    ]
    for end in ends:
        rest()
        end()
        qtbot.wait(2 * round(MESH_REST_DELAY * 1000))
        assert searched == []
        if end is ends[0]:
            # a drag, then its release beside the canvas
            qtbot.mouseMove(canvas, place + QPoint(30, 0))
            qtbot.wait(2 * round(MESH_REST_DELAY * 1000))
            qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(-9, 5))
            qtbot.wait(2 * round(MESH_REST_DELAY * 1000))
            assert searched == []
    assert not label.isVisible()


@pytest.mark.usefixtures("vtk_shown")
def test_the_text_that_enter_brings_goes_with_the_focus_but_not_the_mouse_s(qtbot: QtBot) -> None:
    _view, widget = _hovered_mesh(qtbot, TEXT_CASES["points"].pick().view())
    canvas, label = widget.canvas, widget.hover_label
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    assert _rest_text(qtbot, widget).startswith("Cell: ")
    QApplication.sendEvent(canvas, QFocusEvent(QEvent.Type.FocusOut))
    assert not label.isVisible()
    _hover(canvas, _place_of(TEXT_CASES["points"].pick(), widget))
    _rest_text(qtbot, widget)
    QApplication.sendEvent(canvas, QFocusEvent(QEvent.Type.FocusOut))
    assert label.isVisible()


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("end", ["disabled", "hidden", "lost"])
@pytest.mark.parametrize("distance", [0, 30])
def test_a_press_whose_release_never_comes_turns_the_mesh_no_more(
    qtbot: QtBot, end: str, distance: int
) -> None:
    view, widget = _hovered_mesh(qtbot, TEXT_CASES["points"].pick().view())
    canvas = widget.canvas
    camera = view.mesh.camera
    before = widget.camera()
    moves: list[object] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    center = canvas.rect().center()
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=center)
    if distance > 0:
        qtbot.mouseMove(canvas, center + QPoint(distance, 0))
    if end == "disabled":
        view.mesh.is_enabled = False
        view.mesh.is_enabled = True
        # the release, now that the view takes it: of a press that is over
        qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=center)
    elif end == "hidden":
        view.mesh.is_visible = False
        view.mesh.is_visible = True
    # the pointer comes back with no button
    _hover(canvas, center + QPoint(60, 20))
    turned = widget.camera()
    _hover(canvas, center + QPoint(90, 40))
    assert _same_camera(widget.camera(), turned)
    if end == "lost" and distance > 0:
        assert moves == [turned]  # the user's own
    else:
        assert (moves, view.mesh.camera) == ([], camera)
        assert _same_camera(turned, before)
    # the view follows the app again, then the user
    view.mesh.camera = CameraPreset.TOP
    assert _same_camera(widget.camera(), _fitted(view.mesh, widget))
    moves.clear()
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseMove(canvas, center + QPoint(30, 0))
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(30, 0))
    assert moves == [widget.camera()]


@pytest.mark.usefixtures("vtk_shown")
def test_enter_searches_nothing_while_the_user_turns_the_mesh(qtbot: QtBot) -> None:
    view, widget = _hovered_mesh(qtbot, TEXT_CASES["points"].pick().view())
    canvas, center = widget.canvas, widget.canvas.rect().center()
    picks: list[MeshPick] = []
    view.mesh.clicked.connect(picks.append)
    qtbot.mousePress(canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    qtbot.mouseMove(canvas, center + QPoint(30, 0))
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    qtbot.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(30, 0))
    assert picks == []
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    assert len(picks) == 1


@pytest.mark.usefixtures("vtk_shown")
def test_the_next_step_of_a_field_keeps_what_the_search_was_made_ready_with(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vtkmodules.vtkCommonDataModel import (  # noqa: PLC0415 (VTK, with a display only)
        vtkStaticCellLocator,
    )

    made: list[object] = []

    def counted() -> object:
        made.append(None)
        return vtkStaticCellLocator()

    monkeypatch.setattr("composeui.qtcore.widgets.qmesh.vtkStaticCellLocator", counted)
    case = TEXT_CASES["points"].pick()
    view, widget = _hovered_mesh(qtbot, case.view())
    _hover(widget.canvas, _place_of(case, widget))
    assert _rest_text(qtbot, widget) == TEXT_CASES["points"].text
    first = len(made)
    mesh = view.mesh.mesh
    assert mesh is not None
    values = 2 * mesh.fields["Temperature"].values
    view.mesh.mesh = mesh.with_fields({"Temperature": MeshField(values, on=FieldLocation.POINTS)})
    assert _rest_text(qtbot, widget) == "Cell: 1\nPoint: 9\nTemperature: 6"
    assert len(made) == first
    # another mesh: its own cells
    view.mesh.mesh = skinned_cubes()
    assert _rest_text(qtbot, widget) == "Cell: 8\nPoint: 9"


@pytest.mark.usefixtures("vtk_shown")
def test_the_text_at_the_mouse_stays_in_the_view(qtbot: QtBot) -> None:
    view, widget = _hovered_mesh(qtbot, TEXT_CASES["points"].pick().view())
    canvas, label = widget.canvas, widget.hover_label
    # the mesh all over the canvas: up to its corners
    view.mesh.camera = MeshCamera(position=(1, -1.2, 0.5), focal_point=(1, 0, 0.5))
    for corner in (QPoint(6, 6), QPoint(canvas.width() - 6, canvas.height() - 6)):
        _hover(canvas, corner)
        _rest_text(qtbot, widget)
        assert canvas.rect().contains(label.geometry())
        assert not label.geometry().contains(corner)


def _hover(canvas: QWidget, position: QPoint) -> None:
    """Move the pointer over `canvas` to `position`, no button down."""
    point = QPointF(position)
    # sent: Qt moves no pointer on Wayland
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        point,
        QPointF(canvas.mapToGlobal(position)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(canvas, event)


def _axis_handle(widget: Any, axis: int, *, plus: bool) -> QPoint:
    """Find where the pointer is over the end of an axis of the corner: +x is 0, plus."""
    canvas = widget.canvas
    axes = widget.orientation_axes.GetRepresentation()
    for x in range(canvas.width() - 140, canvas.width(), 3):
        for y in range(0, 140, 3):
            _hover(canvas, QPoint(x, y))
            if (axes.GetPickedAxis(), axes.GetPickedDir()) == (axis, 0 if plus else 1):
                return QPoint(x, y)
    message = f"No end of the axis {axis} in the corner"
    raise AssertionError(message)


@pytest.mark.usefixtures("vtk_shown")
def test_a_user_who_clicks_an_axis_in_the_corner_looks_along_it(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | CameraPreset | CameraSide | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    fitted = widget.camera()
    view.mesh.orientation_axes = True
    qtbot.mouseClick(
        widget.canvas, Qt.MouseButton.LeftButton, pos=_axis_handle(widget, 0, plus=True)
    )
    # from +x, as far as before, +z up: a move of the user's
    assert moves == [widget.camera()]
    camera = widget.camera()
    assert camera.focal_point == pytest.approx(fitted.focal_point)
    sight = [p - f for p, f in zip(camera.position, camera.focal_point)]
    assert sight == pytest.approx([_distance(fitted), 0, 0])
    assert camera.view_up == pytest.approx((0, 0, 1))

    top = _axis_handle(widget, 2, plus=True)
    view.mesh.orientation_axes = False
    _hover(widget.canvas, top)
    qtbot.mouseClick(widget.canvas, Qt.MouseButton.LeftButton, pos=top)
    # no axes: a click that turns nothing
    assert widget.camera() == pytest.approx(camera)
    view.mesh.orientation_axes = True
    top = _axis_handle(widget, 2, plus=True)
    qtbot.mouseClick(widget.canvas, Qt.MouseButton.LeftButton, pos=top)
    camera = widget.camera()
    assert [p - f for p, f in zip(camera.position, camera.focal_point)] == pytest.approx(
        [0, 0, _distance(fitted)]
    )
    assert camera.view_up == pytest.approx((0, 1, 0))


def _distance(camera: MeshCamera) -> float:
    """Get how far the camera stands from the point it looks at."""
    return math.dist(camera.position, camera.focal_point)


def _wheel(canvas: QWidget, position: QPoint, delta: QPoint) -> None:
    """Turn the wheel over `canvas` by `delta`, in eighths of a degree."""
    point = QPointF(position)
    event = QWheelEvent(
        point,
        QPointF(canvas.mapToGlobal(position)),
        QPoint(),
        delta,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003 (Qt's own constructor: not inverted)
    )
    QApplication.sendEvent(canvas, event)


def _shown_beside(qtbot: QtBot) -> tuple[_MeshMainView, Any]:
    """Show two deformed cubes in a window, with their edges before the deformation."""
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = _fielded_cubes()
    view.mesh.deformation = "Displacement"
    view.mesh.undeformed = UndeformedEdges()
    return view, widget


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_follows_a_dark_palette(qtbot: QtBot) -> None:
    view, widget = _shown_beside(qtbot)
    view.mesh.shown_groups = ["left"]
    light_grey = _actor_faces_and_colors(widget)[1][1]
    palette = widget.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#202020"))
    widget.setPalette(palette)
    assert widget.renderer.GetBackground() == pytest.approx(_rgb("#202020"), abs=1e-3)
    group_color, other_color = (color for _faces, color in _actor_faces_and_colors(widget))
    assert group_color == _rgb(series_color(0, is_dark=True))
    assert _is_grey(other_color)
    assert other_color != light_grey
    before = widget.undeformed.drawn[0][1].GetProperty().GetColor()
    assert before == pytest.approx(_rgb(MESH_OTHER_GREY[True]), abs=1e-3)


@pytest.mark.usefixtures("vtk_shown")
def test_vtk_s_own_keys_leave_the_mesh_view_as_the_app_set_it(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | CameraPreset | CameraSide | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    camera = MeshCamera(position=(1, 0.5, 8), focal_point=(1, 0.5, 0.5), view_up=(0, 1, 0))
    view.mesh.camera = camera
    widget.canvas.setFocus()
    for key in "wrf":  # VTK's wireframe, camera reset and fly to the point under the mouse
        qtbot.keyClick(widget.canvas, key)
    assert widget.actors[0].GetProperty().GetRepresentationAsString() == "Surface"
    assert widget.camera().position == pytest.approx(camera.position)
    assert moves == []


def _runs(names: Sequence[str]) -> list[tuple[str, float]]:
    """Get each run of one name in a row, in order, with its share of the row, "" left out."""
    kept = [name for name in names if name != ""]
    return [(name, len(list(run)) / len(kept)) for name, run in itertools.groupby(kept)]


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("on", [*FieldLocation])
def test_a_field_s_bands_have_their_sharp_edges_where_the_legend_says(
    qtbot: QtBot, on: FieldLocation
) -> None:
    from tests.beam import banded_square  # noqa: PLC0415 (NumPy's)

    view, widget = _shown_mesh(qtbot)
    view.mesh.edges = False
    view.mesh.camera = CameraPreset.TOP
    view.mesh.mesh = banded_square(on)
    view.mesh.color_scale = ColorScale(["#ff0000", "#00ff00", "#0000ff"], bands=3)
    view.mesh.shown_field = "Level"
    image = widget.canvas.grabFramebuffer()

    def name(x: int) -> str:
        pixel = image.pixelColor(x, image.height() // 2)
        parts = {"red": pixel.red(), "green": pixel.green(), "blue": pixel.blue()}
        top = max(parts, key=parts.__getitem__)
        rest = [value for key, value in parts.items() if key != top]
        # a color of the scale alone, not a mix of two: the background is grey
        return top if parts[top] > 100 and max(rest) < 20 else "mixed" if max(rest) < 40 else ""

    runs = _runs([name(x) for x in range(image.width())])
    assert [run for run, _ in runs] == ["red", "green", "blue"]
    assert [share for _, share in runs] == pytest.approx([1 / 3] * 3, abs=0.01)


def _colors_drawn(widget: Any) -> set[str]:
    """Get the colors of the pixels that the mesh view's canvas shows, each opaque."""
    image = widget.canvas.grabFramebuffer()
    pixels = [
        image.pixelColor(x, y)
        for x in range(0, image.width(), 10)
        for y in range(0, image.height(), 10)
    ]
    # a compositor blends a pixel that isn't with the window behind it
    assert {pixel.alpha() for pixel in pixels} == {255}
    return {pixel.name() for pixel in pixels}


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_draws_in_its_window_and_again_in_another_one(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    is_dark = widget.palette().base().color().lightness() < 128
    color = series_color(0, is_dark=is_dark)

    # lit faces show shades of the mesh's color, blue: its blue stays well above its red,
    # which the background's grey and the edges' don't
    def shows_mesh() -> bool:
        return any(QColor(name).blue() > QColor(name).red() + 60 for name in _colors_drawn(widget))

    assert QColor(color).blue() > QColor(color).red() + 60
    assert shows_mesh()
    # a new window: Qt drops the canvas's OpenGL context and makes another one
    window = QWidget()
    qtbot.addWidget(window)
    QVBoxLayout(window).addWidget(widget)
    window.resize(500, 450)
    window.show()
    qtbot.waitExposed(window)
    assert shows_mesh()
    view.mesh.shown_groups = ["left"]
    assert shows_mesh()
    window.resize(800, 450)  # a wider canvas: Qt makes its framebuffer again
    qtbot.waitUntil(lambda: widget.canvas.width() > 700)
    assert shows_mesh()
    widget.setParent(None)  # the test's own widget again, which pytest-qt closes


def _field_scalars(actor: Any) -> list[float] | None:
    """Get the field's positions that an actor maps through its lookup table; None if it doesn't."""
    mapper = actor.GetMapper()
    if not mapper.GetScalarVisibility():
        return None
    mapper.Update()
    data = mapper.GetInput()
    on_points = mapper.GetScalarModeAsString() == "UsePointFieldData"
    array = (data.GetPointData() if on_points else data.GetCellData()).GetArray(
        mapper.GetArrayName()
    )
    return [array.GetValue(index) for index in range(array.GetNumberOfTuples())]


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_colors_its_groups_by_a_field_through_the_scale_s_table(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    is_dark = widget.palette().base().color().lightness() < 128
    view.mesh.mesh = _fielded_cubes()
    view.mesh.color_scale = ColorScale(["#ff0000", "#0000ff"])
    view.mesh.shown_field = "Cell"
    # the left cube at the low end, the right one at the high end
    # the outer faces: 5 a cube
    assert _field_scalars(widget.actors[0]) == [0.0] * 5 + [1.0] * 5
    table = widget.actors[0].GetMapper().GetLookupTable()
    assert table.GetNumberOfTableValues() == 256
    assert tuple(round(part, 3) for part in table.GetTableValue(0)[:3]) == _rgb("#ff0000")
    assert tuple(round(part, 3) for part in table.GetTableValue(255)[:3]) == _rgb("#0000ff")
    assert tuple(round(part, 3) for part in table.GetNanColor()[:3]) == _rgb(
        MESH_OTHER_GREY[is_dark]
    )
    assert widget.actors[0].GetMapper().GetInterpolateScalarsBeforeMapping()
    assert widget.legend.title.text() == "Cell"

    # red and blue faces, lit: no group's color would show red
    def shows(hue: str) -> bool:
        colors = [QColor(name) for name in _colors_drawn(widget)]
        if hue == "red":
            return any(color.red() > color.blue() + 60 for color in colors)
        return any(color.blue() > color.red() + 60 for color in colors)

    qtbot.waitUntil(lambda: shows("red") and shows("blue"))
    # other colors, or another text, at the same positions: the same actors, a large mesh's
    # surfaces take a while to make again
    actors = list(widget.actors)
    view.mesh.color_scale = ColorScale(["#00ff00", "#0000ff"])
    view.mesh.magnitude_text = "Norm"
    assert widget.actors == actors
    assert tuple(round(part, 3) for part in table.GetTableValue(0)[:3]) == _rgb("#00ff00")
    qtbot.waitUntil(lambda: not shows("red"))
    # the shown group's cells only: the other cells keep their grey
    view.mesh.shown_groups = ["right"]
    assert _field_scalars(widget.actors[0]) == [1.0] * 6
    assert _field_scalars(widget.actors[1]) is None
    assert _is_grey(widget.actors[1].GetProperty().GetColor())
    view.mesh.shown_groups = []
    view.mesh.shown_field = "Displacement"
    view.mesh.shown_component = 0
    scalars = _field_scalars(widget.actors[0])
    assert scalars is not None
    assert sorted(set(scalars)) == [0.0, 0.5, 1.0]
    view.mesh.value_format = "{:.1e}"
    assert widget.legend.bar.marks[-1][1] == "2.0e+00"
    view.mesh.field_range = (0, 4)  # a new range keeps the format
    assert widget.legend.bar.marks[-1][1] == "4.0e+00"
    view.mesh.shown_field = None
    assert _field_scalars(widget.actors[0]) is None
    assert widget.legend.isHidden()


@pytest.mark.usefixtures("vtk_shown")
def test_the_skin_of_3d_cells_is_drawn_in_their_place_and_takes_their_values(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = skinned_cubes()
    # a quad at each of the 10 places, and the line
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [11]
    view.mesh.shown_field = "Cell"
    # the left cube's value wins over its skin's; the right cube has none: its skin's
    scalars = _field_scalars(widget.actors[0])
    assert scalars is not None
    assert (scalars[0], sorted(scalars[1:])) == (0.5, [0.0] * 5 + [1.0] * 5)
    view.mesh.shown_field = "Corner"
    scalars = _field_scalars(widget.actors[0])
    assert scalars is not None
    assert (scalars[:2], sorted(scalars[2:])) == ([0.5] * 2, [0.0] * 20 + [1.0] * 20)
    # the skin's group draws the places of the block's, in its own color
    view.mesh.shown_field = None
    view.mesh.shown_groups = ["skin", "block"]
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [10, 0, 1]
    # the block not shown: its values color no cell, and the other cells keep their faces
    view.mesh.shown_groups = ["skin"]
    view.mesh.field_range = (1, 3)
    view.mesh.shown_field = "Cell"
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [10, 11]
    assert _field_scalars(widget.actors[0]) == [1.0] * 10
    # the skin among the other cells: a face at each place there too, the left cube's face
    # against the right one, and the line
    view.mesh.shown_groups = ["right"]
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [6, 12]


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("field", [None, "Cell", "Corner"])
def test_a_group_without_cells_draws_nothing_beside_the_others(
    qtbot: QtBot, field: str | None
) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = skinned_cubes()
    view.mesh.other_cells = OtherCells.HIDDEN
    view.mesh.shown_field = field
    view.mesh.shown_groups = ["missing", "skin"]
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [0, 10]
    view.mesh.shown_groups = ["missing"]
    assert [faces for faces, _color in _actor_faces_and_colors(widget)] == [0]


def _corner_values(actor: Any) -> list[tuple[int, int, int]]:
    """Get the cube of each corner of each face that an actor draws, its point, and its value.

    The value is the field's position on the scale times 1000. Each face has points of its own:
    no point is drawn by two faces.
    """
    from vtkmodules.util.numpy_support import vtk_to_numpy  # noqa: PLC0415 (with a display only)

    mapper = actor.GetMapper()
    mapper.Update()
    data = mapper.GetInput()
    points = vtk_to_numpy(data.GetPoints().GetData())
    values = vtk_to_numpy(data.GetPointData().GetArray(mapper.GetArrayName()))
    corners = []
    drawn: list[int] = []
    for cells, is_line in ((data.GetLines(), True), (data.GetPolys(), False)):
        offsets = vtk_to_numpy(cells.GetOffsetsArray()).tolist()
        connectivity = vtk_to_numpy(cells.GetConnectivityArray()).tolist()
        drawn += connectivity
        for start, end in zip(offsets, offsets[1:]):
            face = connectivity[start:end]
            # the line is cell 2; the left cube's faces have their points at x = 0 or 1, the
            # right one's at 1 or 2
            cell = 2 if is_line else int(points[face, 0].max() > 1.5)
            corners += [
                (cell, round(float(points[point] @ [4, 2, 1])), round(float(values[point]) * 1000))
                for point in face
            ]
    assert sorted(drawn) == list(range(len(points)))
    return corners


def _x_spans(widget: Any) -> list[tuple[float, float]]:
    """Get the lowest and the highest x of the points that each actor draws."""
    spans = []
    for actor in widget.actors:
        actor.GetMapper().Update()
        bounds = actor.GetMapper().GetInput().GetBounds()
        spans.append((round(bounds[0], 6), round(bounds[1], 6)))
    return spans


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_colors_each_face_by_its_own_cell_s_values_at_its_corners(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    cubes = _fielded_cubes()
    # and a line along the cubes' edge, cell 2: its corners after the cubes'
    view.mesh.mesh = Mesh(
        cubes.points,
        {**cubes.cells, CellType.LINE: [[0, 8]]},
        fields={
            "Corner": MeshField(
                [*cubes.fields["Corner"].values.tolist(), 200, 208], on=FieldLocation.CORNERS
            ),
            "Displacement": cubes.fields["Displacement"],
            "Cell": MeshField([0, 1, 2], on=FieldLocation.CELLS),
        },
    )
    view.mesh.field_range = (0, 1000)
    view.mesh.shown_field = "Corner"
    corners = _corner_values(widget.actors[0])
    # the line and the outer faces, 5 a cube: each corner has its own cell's value at its point
    assert len(corners) == 2 + 10 * 4
    assert all(value == 100 * cell + point for cell, point, value in corners)
    # the points that the cubes share, 4 to 7, with a value of each cube
    shared = {value for _cell, point, value in corners if point in range(4, 8)}
    assert shared == {4, 5, 6, 7, 104, 105, 106, 107}
    # moved by a deformation, and in other colors: still at their own values
    view.mesh.deformation = "Displacement"
    actors = list(widget.actors)
    view.mesh.color_scale = ColorScale(["#00ff00", "#0000ff"])
    assert widget.actors == actors
    assert _x_spans(widget) == [(0, 4)]
    moved = _corner_values(widget.actors[0])
    assert [value for *_, value in moved] == [value for *_, value in corners]
    # a field on the cells: the faces share their points again
    view.mesh.field_range = None
    view.mesh.shown_field = "Cell"
    mapper = widget.actors[0].GetMapper()
    mapper.Update()
    assert mapper.GetInput().GetNumberOfPoints() == 12
    assert _field_scalars(widget.actors[0]) == [1.0] + [0.0] * 5 + [0.5] * 5


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_moves_its_points_by_a_deformation_times_its_scale(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = _fielded_cubes()
    # the displacement is x along x: a point at x moves to x + scale * x
    view.mesh.deformation = "Displacement"
    view.mesh.deformation_scale = 0.5
    assert _x_spans(widget) == [(0, 3)]
    # the scale alone: the same actors, a large mesh's surfaces take a while to make again
    actors = list(widget.actors)
    view.mesh.deformation_scale = 1
    assert widget.actors == actors
    assert _x_spans(widget) == [(0, 4)]
    # the groups drawn again, the field shown on them: both deformed
    view.mesh.shown_groups = ["right"]
    view.mesh.shown_field = "Cell"
    assert _x_spans(widget) == [(2, 4), (0, 2)]
    assert _field_scalars(widget.actors[0]) == [1.0] * 6
    view.mesh.shown_groups = []
    # a field on the cells, and a mesh without the field: the points where they are
    view.mesh.deformation = "Cell"
    assert _x_spans(widget) == [(0, 2)]
    view.mesh.deformation = "Displacement"
    view.mesh.mesh = _two_cubes()
    assert _x_spans(widget) == [(0, 2)]
    view.mesh.mesh = _fielded_cubes()
    assert _x_spans(widget) == [(0, 4)]
    view.mesh.deformation = None
    assert _x_spans(widget) == [(0, 2)]


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_fits_the_deformed_mesh_until_the_user_moves_it(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = _fielded_cubes()
    undeformed = widget.camera()
    # the displacement is x along x: the two cubes go from 0 to 2 + scale * 2
    view.mesh.deformation = "Displacement"
    assert widget.camera().focal_point == pytest.approx((2, 0.5, 0.5))
    assert _distance(widget.camera()) > _distance(undeformed)
    view.mesh.deformation_scale = 4
    assert widget.camera().focal_point == pytest.approx((5, 0.5, 0.5))
    view.mesh.camera = CameraPreset.TOP
    assert widget.camera().focal_point == pytest.approx((5, 0.5, 0.5))
    view.mesh.camera = None
    view.mesh.deformation = None
    assert _same_camera(widget.camera(), undeformed)

    _wheel(widget.canvas, widget.canvas.rect().center(), QPoint(0, 120))
    user = widget.camera()
    view.mesh.deformation = "Displacement"
    view.mesh.deformation_scale = 2
    assert _same_camera(widget.camera(), user)
    # fitted again from the user's side: the deformed mesh
    view.mesh.fit_camera()
    assert widget.camera().focal_point == pytest.approx((3, 0.5, 0.5))


def _undeformed_x_spans(widget: Any) -> list[tuple[float, float]]:
    """Get the lowest and the highest x of what is drawn of the mesh before its deformation."""
    actors = [actor for _surface, actor in widget.undeformed.drawn]
    # these and the mesh's own: nothing that was drawn before stays
    shown = widget.renderer.GetActors()
    assert shown.GetNumberOfItems() == len(widget.actors) + len(actors)
    assert all(shown.IsItemPresent(actor) for actor in actors)
    return [actor.GetBounds()[:2] for actor in actors if actor.GetVisibility()]


@pytest.mark.usefixtures("vtk_shown")
def test_a_camera_that_stays_shows_the_whole_mesh_as_its_deformation_grows(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    mesh = view.mesh
    mesh.mesh = _fielded_cubes()
    # along x, the axis that the two cubes stretch on: from 0 to 2, then to 22
    mesh.camera = MeshCamera(position=(40, 0.5, 0.5), focal_point=(0, 0.5, 0.5))
    mesh.deformation = "Displacement"
    for scale in (0, 10):
        mesh.deformation_scale = scale
        _lowest, highest = _x_spans(widget)[0]
        nearest, _farthest = widget.renderer.GetActiveCamera().GetClippingRange()
        assert nearest < 40 - highest


@pytest.mark.usefixtures("vtk_shown")
def test_the_mesh_before_its_deformation_stays_where_it_was_beside_the_deformed_one(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    mesh = view.mesh
    mesh.mesh = _fielded_cubes()
    mesh.undeformed = UndeformedEdges()
    assert _undeformed_x_spans(widget) == []  # nothing moves
    # the displacement is x along x: a point at x moves to x + scale * x
    mesh.deformation = "Displacement"
    assert _undeformed_x_spans(widget) == [(0, 2)]
    # another scale, field or look: the same actors, whose surfaces the GPU has
    drawn = list(widget.undeformed.drawn)
    mesh.deformation_scale = 3
    mesh.shown_field = "Cell"
    assert _x_spans(widget) == [(0, 8)]
    prop = drawn[0][1].GetProperty()
    assert (prop.GetRepresentationAsString(), prop.GetOpacity()) == ("Wireframe", 1)
    mesh.edge_width = 2.5
    assert prop.GetLineWidth() == 2.5
    mesh.undeformed = UndeformedSurface(opacity=0.4)
    assert (prop.GetRepresentationAsString(), prop.GetOpacity()) == ("Surface", 0.4)
    assert prop.GetColor() == pytest.approx(_rgb(MESH_OTHER_GREY[False]), abs=1e-3)
    assert widget.undeformed.drawn == drawn
    # the groups shown, not the other cells
    mesh.shown_groups = ["right"]
    assert _undeformed_x_spans(widget) == [(1, 2)]
    mesh.shown_groups = []
    # an animation through a scale of 0 makes nothing again
    drawn = list(widget.undeformed.drawn)
    mesh.deformation_scale = 0
    assert _undeformed_x_spans(widget) == []
    mesh.deformation_scale = 1
    assert _undeformed_x_spans(widget) == [(0, 2)]
    assert widget.undeformed.drawn == drawn
    mesh.deformation = None
    assert _undeformed_x_spans(widget) == []
    mesh.deformation = "Displacement"
    assert _undeformed_x_spans(widget) == [(0, 2)]
    mesh.undeformed = None
    assert _undeformed_x_spans(widget) == []
    mesh.undeformed = UndeformedEdges()
    mesh.mesh = None
    assert _undeformed_x_spans(widget) == []


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_fits_the_mesh_before_its_deformation_too_while_it_shows(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    view.mesh.mesh = _fielded_cubes()
    view.mesh.deformation = "Displacement"
    view.mesh.deformation_scale = -3  # the two cubes go from -4 to 0, and were from 0 to 2
    assert widget.camera().focal_point == pytest.approx((-2, 0.5, 0.5))
    view.mesh.undeformed = UndeformedSurface()
    assert widget.camera().focal_point == pytest.approx((-1, 0.5, 0.5))
    view.mesh.deformation_scale = -4
    assert widget.camera().focal_point == pytest.approx((-2, 0.5, 0.5))
    view.mesh.camera = CameraPreset.TOP
    assert widget.camera().focal_point == pytest.approx((-2, 0.5, 0.5))
    view.mesh.undeformed = None
    assert widget.camera().focal_point == pytest.approx((-3, 0.5, 0.5))
    # the camera of the app stays, and the image is deep enough for what comes beside
    camera = MeshCamera(position=(20, 0.5, 0.5), focal_point=(-3, 0.5, 0.5))
    view.mesh.camera = camera
    view.mesh.undeformed = UndeformedSurface()
    assert _same_camera(widget.camera(), camera)
    nearest, _farthest = widget.renderer.GetActiveCamera().GetClippingRange()
    # the mesh before goes up to x = 2, the deformed one to 0: VTK adds a margin to both
    assert nearest < 15


def _colors_in(image: QImage, top: int, bottom: int) -> list[QColor]:
    """Get the colors of every other pixel of `image`'s rows from `top` to `bottom`."""
    return [
        image.pixelColor(x, y) for x in range(0, image.width(), 2) for y in range(top, bottom, 2)
    ]


def _shows_the_y_axis(image: QImage, size: int) -> bool:
    """Whether the top right corner of `image`, `size` pixels wide and high, has the y axis."""
    corner = image.copy(image.width() - size, 0, size, size)
    return any(_is_y_axis(color) for color in _colors_in(corner, 0, size))


def _is_y_axis(color: QColor) -> bool:
    """Tell whether `color` is the y axis's: no scale from red to blue has it."""
    axis = QColor(MESH_AXIS_COLORS[1])
    return all(
        abs(shown - expected) < 40
        for shown, expected in zip(
            (color.red(), color.green(), color.blue()), (axis.red(), axis.green(), axis.blue())
        )
    )


def _dark_window(qtbot: QtBot, widget: QWidget) -> QWidget:
    """Show `widget` in a window of a dark palette, which the widget inherits."""
    window = QWidget()
    qtbot.addWidget(window)
    palette = window.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#202020"))
    palette.setColor(QPalette.ColorRole.Window, QColor("#202020"))
    window.setPalette(palette)
    QVBoxLayout(window).addWidget(widget)
    window.resize(500, 450)
    window.show()
    qtbot.waitExposed(window)
    return window


@pytest.mark.usefixtures("vtk_shown")
def test_a_user_saves_the_mesh_view_s_image_light_and_twice_as_large_under_a_dark_palette(
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    view, widget = _shown_beside(qtbot)
    window = _dark_window(qtbot, widget)
    picked = ["", "beam", "beam field.png", "missing/beam.png"]
    asked: list[tuple[str, str, str]] = []

    def get_save_file_name(
        _parent: QWidget, caption: str, name: str, filters: str
    ) -> tuple[str, str]:
        asked.append((caption, name, filters))
        name = picked.pop(0)
        return (str(tmp_path / name) if name else ""), filters

    monkeypatch.setattr(QFileDialog, "getSaveFileName", get_save_file_name)
    button = widget.save_image_button
    assert button.text() == "Save Image"
    shown = widget.canvas.grabFramebuffer()
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)  # canceled
    assert list(tmp_path.iterdir()) == []

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    image = QImage(str(tmp_path / "beam.png"))
    title, canvas = widget.title.geometry(), widget.canvas.geometry()
    assert (image.width(), image.height()) == (
        widget.width() * 2,
        (canvas.bottom() + 1 - title.top()) * 2,
    )
    mesh_top = (canvas.top() - title.top()) * 2
    # white around the mesh, the light group color on it, the title in dark text above it
    assert image.pixelColor(2, mesh_top + 2).name() == "#ffffff"
    light_blue = QColor(series_color(0, is_dark=False))
    assert any(
        abs(color.hue() - light_blue.hue()) < 10 and color.saturation() > 100
        for color in _colors_in(image, mesh_top, image.height())
    )
    assert any(color.lightness() < 80 for color in _colors_in(image, 0, mesh_top))
    # the screen as it was: dark, as large, edges as thin
    assert widget.canvas.grabFramebuffer() == shown
    assert widget.actors[0].GetProperty().GetLineWidth() == MESH_LINE_WIDTH
    # and it follows its window's palette again
    palette = window.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#f0f0f0"))
    window.setPalette(palette)
    assert widget.renderer.GetBackground() == pytest.approx(_rgb("#f0f0f0"), abs=1e-3)

    view.mesh.mesh = _fielded_cubes()
    view.mesh.color_scale = ColorScale(["#ff0000", "#0000ff"])
    view.mesh.shown_field = "Cell"
    view.mesh.title = ""
    view.mesh.orientation_axes = True
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    # without a title, from the mesh's top to the legend's bottom
    image = QImage(str(tmp_path / "beam field.png"))
    canvas, legend = widget.canvas.geometry(), widget.legend.geometry()
    assert image.height() == (legend.bottom() + 1 - canvas.top()) * 2
    # the axes of the corner on the screen only: a control, not part of the figure
    assert _shows_the_y_axis(widget.canvas.grabFramebuffer(), 130)
    assert not _shows_the_y_axis(image, 260)
    # the legend's bar under the mesh, from red to blue
    legend_colors = _colors_in(image, (legend.top() - canvas.top()) * 2, image.height())
    assert any(color.red() > 200 and color.blue() < 60 for color in legend_colors)
    assert any(color.blue() > 200 and color.red() < 60 for color in legend_colors)
    # a folder that doesn't exist: the user's file isn't there, and the log says so
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI"):
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert not (tmp_path / "missing").exists()
    assert "Cannot save the mesh view's image to" in caplog.text
    assert (
        asked
        == [("Save Image", "Beam.png", "PNG (*.png)")] * 2
        + [("Save Image", "mesh.png", "PNG (*.png)")] * 2
    )
    view.mesh.is_enabled = False
    assert not button.isEnabled()
    widget.setParent(None)  # the test's own widget again, which pytest-qt closes


def _drawn_surface(widget: Any) -> Any:
    """Get the surface that the first actor draws, moved by the deformation if any."""
    mapper = widget.actors[0].GetMapper()
    mapper.Update()
    return mapper.GetInput()


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_keeps_its_surface_while_only_values_change(qtbot: QtBot) -> None:
    """Making the surface of a large mesh takes long: a computation's next step keeps it."""
    view, widget = _shown_mesh(qtbot)
    cubes = _fielded_cubes()
    view.mesh.mesh = cubes
    view.mesh.shown_groups = ["left"]
    faces = _drawn_surface(widget).GetPolys()

    view.mesh.shown_field = "Cell"
    assert _drawn_surface(widget).GetPolys() is faces
    assert _field_scalars(widget.actors[0]) == [0.0] * 6
    view.mesh.field_range = (-1, 1)
    assert _drawn_surface(widget).GetPolys() is faces
    assert _field_scalars(widget.actors[0]) == [0.5] * 6
    view.mesh.deformation = "Displacement"
    assert _drawn_surface(widget).GetPolys() is faces
    fields = {**cubes.fields, "Cell": MeshField([1, 0], on=FieldLocation.CELLS)}
    view.mesh.mesh = Mesh(cubes.points, cubes.cells, cubes.groups, fields)
    assert _drawn_surface(widget).GetPolys() is faces
    assert _field_scalars(widget.actors[0]) == [1.0] * 6
    view.mesh.shown_field = view.mesh.deformation = None
    assert _drawn_surface(widget).GetPointData().GetArray("composeui deformation") is None
    assert widget.lookup_table is None


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_draws_another_surface_once_its_groups_points_or_cells_change(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    cubes = _two_cubes()
    view.mesh.mesh = cubes
    view.mesh.shown_groups = ["left"]
    left = _drawn_surface(widget).GetBounds()

    # one change at a time, each from the mesh before
    view.mesh.shown_groups = ["right"]
    right = _drawn_surface(widget).GetBounds()
    assert right != left
    groups = {"right": cubes.groups["left"]}
    view.mesh.mesh = Mesh(cubes.points, cubes.cells, groups)
    assert _drawn_surface(widget).GetBounds() == left
    cells = {CellType.HEXAHEDRON: cubes.cells[CellType.HEXAHEDRON][::-1]}
    view.mesh.mesh = Mesh(cubes.points, cells, groups)
    assert _drawn_surface(widget).GetBounds() == right
    view.mesh.mesh = Mesh(cubes.points * 2, cells, groups)
    assert _drawn_surface(widget).GetBounds() == tuple(2 * bound for bound in right)


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_lets_go_of_a_mesh_that_another_one_or_none_replaces(qtbot: QtBot) -> None:
    """A large mesh takes hundreds of megabytes: the surfaces kept don't keep theirs."""
    view, _widget = _shown_mesh(qtbot)
    for next_mesh in (_two_cubes(), None):
        view.mesh.mesh = None  # else the surfaces kept may be those of an equal mesh before
        shown = _two_cubes()
        view.mesh.mesh = shown
        points = weakref.ref(shown.points)
        del shown
        view.mesh.mesh = next_mesh
        gc.collect()
        assert points() is None


def _mesh_on_a_page(qtbot: QtBot, mesh: Mesh) -> tuple[QWidget, Any]:
    """Show `mesh` on a page that the test deletes: pytest-qt would close it once deleted."""
    view = MeshView(mesh=mesh)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    page = QWidget()
    widget: Any = view.renderer.qt_object
    QVBoxLayout(page).addWidget(widget)
    page.show()
    qtbot.waitUntil(widget.canvas.render_window.GetReadyForRendering)
    return page, widget.canvas


def _delete(page: QWidget) -> None:
    """Delete `page` and its widgets, as Qt does for a page that an app removes."""
    page.deleteLater()
    QApplication.sendPostedEvents(page, QEvent.Type.DeferredDelete)


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_deleted_with_its_page_lets_go_of_qt_s_opengl_surface(qtbot: QtBot) -> None:
    """Kept, it crashed PySide later: another object of Qt took its address, and was deleted."""
    page, canvas = _mesh_on_a_page(qtbot, _two_cubes())
    canvas.makeCurrent()
    surface = weakref.ref(QOpenGLContext.currentContext().surface())  # the object that it keeps
    assert surface() is not None
    _delete(page)
    assert surface() is None
    assert not canvas.render_window.GetReadyForRendering()  # its context is released


@pytest.mark.usefixtures("vtk_shown")
@pytest.mark.parametrize("deleted_by", ["qt", "python"])
def test_a_deleted_mesh_view_leaves_nothing_in_memory(
    qtbot: QtBot, capsys: pytest.CaptureFixture[str], deleted_by: str
) -> None:
    """Its mesh takes hundreds of megabytes, which each page opened then closed would add."""
    mesh = _two_cubes()
    view = MeshView(mesh=mesh)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget: Any = view.renderer.qt_object
    widget.show()
    qtbot.waitUntil(widget.canvas.render_window.GetReadyForRendering)
    frees: list[bool] = []  # not the render window itself: held, it would free later than in an app
    widget.canvas.render_window.AddObserver(
        "WindowMakeCurrentEvent",
        lambda *_: frees.append(QOpenGLContext.currentContext() is not None),
    )
    deleted: list[str] = []
    widget.canvas.render_window.AddObserver("DeleteEvent", lambda _, event: deleted.append(event))
    camera = widget.renderer.GetActiveCamera()
    left = [weakref.ref(widget), weakref.ref(widget.canvas), weakref.ref(mesh.points)]
    widget.canvas.doneCurrent()
    frees.clear()
    if deleted_by == "qt":
        _delete(widget)
    del view, widget, mesh
    gc.collect()
    assert [reference() is None for reference in left] == [True, True, True]
    assert deleted == ["DeleteEvent"]
    assert any(frees)  # VTK freed what it had on the GPU, in the view's context
    camera.Azimuth(10)  # an object of VTK that outlives the view calls nothing of it
    assert not capsys.readouterr().err


@pytest.mark.usefixtures("vtk_shown")
def test_a_quad_starts_at_a_3d_cell_s_lowest_point_and_at_a_2d_cell_s_own_first(
    qtbot: QtBot,
) -> None:
    """The first corner sets the diagonal that splits the quad, so how its colors blend.

    VTK's own surfaces start there too.
    """
    view, widget = _shown_mesh(qtbot)
    # the cube's points numbered in no order, so that its faces start at any of them
    numbers = [5, 2, 7, 0, 3, 6, 1, 4]
    corners = dict(zip(numbers, _HEXAHEDRON))
    points = [list(corners[number]) for number in range(8)]
    points += [[3, 0, 0], [4, 0, 0], [4, 1, 0], [3, 1, 0]]
    view.mesh.mesh = Mesh(points, {CellType.HEXAHEDRON: [numbers], CellType.QUAD: [[10, 11, 8, 9]]})
    surface = _drawn_surface(widget)
    quads = [
        [surface.GetCell(index).GetPointIds().GetId(corner) for corner in range(4)]
        for index in range(surface.GetNumberOfCells())
    ]
    solid = [quad for quad in quads if max(quad) < 8]
    assert len(solid) == 6
    assert all(quad[0] == min(quad) for quad in solid)
    assert [quad for quad in quads if quad not in solid] == [[10, 11, 8, 9]]
