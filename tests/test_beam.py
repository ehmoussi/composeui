"""Tests of the example beam: its mesh and groups, and what its sidebar does to the 3D view."""

from __future__ import annotations

from composeui.core.view import MeshCamera, OtherCells
from examples.beam import HEIGHT, WIDTH, BeamMainView, beam


def test_the_beam_s_groups_are_its_clamped_end_its_loaded_end_and_its_top() -> None:
    mesh = beam(6)
    assert mesh.cell_count == 6 * WIDTH * HEIGHT
    assert mesh.bounds() == (0, 6, 0, WIDTH, 0, HEIGHT)
    hexahedra = next(iter(mesh.cells.values()))

    def extent(group: str) -> list[float]:
        """Get the low and high x, y and z of the points of the group's cells."""
        points = mesh.points[hexahedra[mesh.groups[group]].reshape(-1)]
        return [*points.min(axis=0), *points.max(axis=0)]

    assert extent("fixed") == [0, 0, 0, 1, WIDTH, HEIGHT]
    assert extent("load") == [5, 0, 0, 6, WIDTH, HEIGHT]
    assert extent("top") == [0, 0, HEIGHT - 1, 6, WIDTH, HEIGHT]
    # each cell a unit cube, its corners in VTK's order: the bottom face turning
    # counterclockwise seen from above, then the top face above it
    vtk_order = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1)]
    corners = mesh.points[hexahedra]
    offsets = corners - corners[:, :1]
    assert (offsets == [*vtk_order, (0, 1, 1)]).all()


def test_the_sidebar_picks_the_groups_the_rest_and_the_edges_shown() -> None:
    view = BeamMainView()
    assert view.beam.shown_groups == ["fixed", "load"]
    assert view.beam.other_cells is OtherCells.TRANSPARENT
    view.controls.groups.selected_changed.emit(["top"])
    assert view.beam.shown_groups == ["top"]
    view.controls.groups.selected_changed.emit([])
    assert view.beam.shown_groups == []
    view.controls.other_cells.value_changed.emit(OtherCells.HIDDEN)
    assert view.beam.other_cells is OtherCells.HIDDEN
    view.controls.edges.toggled.emit(False)  # noqa: FBT003 (the signal's argument)
    assert not view.beam.edges


def test_a_new_length_makes_a_new_beam_and_the_camera_shows_in_the_sidebar() -> None:
    view = BeamMainView()
    assert view.beam.mesh is not None
    assert view.beam.mesh.cell_count == view.controls.length.value * WIDTH * HEIGHT
    view.controls.length.value_changed.emit(8)
    assert view.beam.mesh.cell_count == 8 * WIDTH * HEIGHT

    view.beam.camera = MeshCamera(position=(1, 2, 30), focal_point=(1, 2, 0), view_up=(0, 1, 0))
    view.beam.camera_changed.emit()  # as the user's move does, once the camera is set
    assert view.controls.camera.text == "Camera at (1.0, 2.0, 30.0)"
    view.controls.fit.clicked.emit()
    assert view.beam.camera is None
    assert view.controls.camera.text == "Fitted to the beam"
