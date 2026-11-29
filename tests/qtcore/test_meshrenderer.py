"""Tests of the Qt mesh view: VTK's canvas with a display, the description without."""

from __future__ import annotations

import logging
import math
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any

import pytest
from qtpy.QtCore import QPoint, QPointF, Qt
from qtpy.QtGui import QColor, QGuiApplication, QPalette, QWheelEvent
from qtpy.QtWidgets import QApplication, QVBoxLayout, QWidget

from composeui.core.chartcolors import series_color
from composeui.core.registry import RendererType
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
from composeui.qtcore._renderers.graphics import _VTK_PLATFORMS, QMeshDescription
from composeui.qtcore.qtrenderer import QtWidgetRenderer

if TYPE_CHECKING:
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


def _shows_vtk() -> bool:
    """Tell whether VTK draws here: in a window of these Qt platforms only (`_mesh_renderer`)."""
    platform = QGuiApplication.platformName()  # once Qt has its application: pytest-qt's
    return platform in _VTK_PLATFORMS and find_spec("vtkmodules") is not None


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
    assert widget.title.text() == "Beam"
    assert widget.description.text() == "Two cubes side by side"
    view.mesh.mesh = _two_cubes()
    view.mesh.shown_groups = ["left"]
    view.mesh.camera = MeshCamera(position=(1, 1, 5), focal_point=(1, 1, 0), view_up=(0, 1, 0))
    view.mesh.title = ""
    view.mesh.description = "The left cube"
    assert widget.title.isHidden()
    assert widget.description.text() == "The left cube"
    view.mesh.renderer.render()  # again, as a page shown again does: the same widget
    assert view.mesh.renderer.qt_object is widget


def _shown_mesh(qtbot: QtBot) -> tuple[_MeshMainView, Any]:
    from composeui.qtcore.widgets.qmesh import QMesh  # noqa: PLC0415 (VTK, with a display only)

    view = _MeshMainView()
    view.mesh.mesh = _two_cubes()
    view.mesh.render(RendererType.QT)
    assert isinstance(view.mesh.renderer, QtWidgetRenderer)
    widget = view.mesh.renderer.qt_object
    assert isinstance(widget, QMesh)
    qtbot.addWidget(widget)
    widget.resize(500, 450)
    widget.show()
    qtbot.waitExposed(widget)
    return view, widget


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
def test_a_mesh_view_fits_the_mesh_until_its_camera_is_set(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    fitted = MeshView.fitted_camera(view.mesh.mesh)
    assert widget.camera().focal_point == pytest.approx(fitted.focal_point)
    assert widget.camera().position == pytest.approx(fitted.position)

    camera = MeshCamera(position=(1, 0.5, 8), focal_point=(1, 0.5, 0.5), view_up=(0, 1, 0))
    view.mesh.camera = camera
    assert widget.camera().position == pytest.approx(camera.position)
    assert widget.camera().view_up == pytest.approx(camera.view_up)
    view.mesh.mesh = Mesh([[10, 10, 10], [11, 10, 10]], {CellType.LINE: [[0, 1]]})
    assert widget.camera().position == pytest.approx(camera.position)
    view.mesh.camera = None
    assert widget.camera().focal_point == pytest.approx((10.5, 10, 10))
    view.mesh.mesh = _two_cubes()
    assert widget.camera().focal_point == pytest.approx(fitted.focal_point)
    assert moves == []


@pytest.mark.usefixtures("vtk_shown")
def test_a_user_who_rotates_or_zooms_the_mesh_sets_the_camera_once_the_move_ends(
    qtbot: QtBot,
) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    center = widget.canvas.rect().center()
    qtbot.mousePress(widget.canvas, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseMove(widget.canvas, center + QPoint(60, 10))
    assert moves == []
    qtbot.mouseRelease(widget.canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 10))
    assert len(moves) == 1
    assert moves[0] == widget.camera()
    assert moves[0] != MeshView.fitted_camera(view.mesh.mesh)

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


@pytest.mark.usefixtures("vtk_shown")
def test_a_mesh_view_follows_a_dark_palette(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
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


@pytest.mark.usefixtures("vtk_shown")
def test_vtk_s_own_keys_leave_the_mesh_view_as_the_app_set_it(qtbot: QtBot) -> None:
    view, widget = _shown_mesh(qtbot)
    moves: list[MeshCamera | None] = []
    view.mesh.camera_changed.connect(lambda: moves.append(view.mesh.camera))
    camera = MeshCamera(position=(1, 0.5, 8), focal_point=(1, 0.5, 0.5), view_up=(0, 1, 0))
    view.mesh.camera = camera
    widget.canvas.setFocus()
    for key in "wrf":  # VTK's wireframe, camera reset and fly to the point under the mouse
        qtbot.keyClick(widget.canvas, key)
    assert widget.actors[0].GetProperty().GetRepresentationAsString() == "Surface"
    assert widget.camera().position == pytest.approx(camera.position)
    assert moves == []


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
