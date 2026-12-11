"""Tests of the example beam: its mesh, groups and fields, and what its sidebar does to the view."""

from __future__ import annotations

from composeui.core.colorscale import ColorScale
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


def test_the_beam_bends_down_from_its_clamped_end_in_tension_above_its_middle() -> None:
    mesh = beam(6)
    displacement = mesh.fields["Displacement"].values
    x, z = mesh.points[:, 0], mesh.points[:, 2]
    assert (displacement[x == 0] == 0).all()
    assert displacement[x == 6, 2].min() == displacement[:, 2].min() < 0
    # the sections turn: the top stretches along x, the bottom shortens
    assert (displacement[(x == 6) & (z == HEIGHT), 0] > 0).all()
    assert (displacement[(x == 6) & (z == 0), 0] < 0).all()
    stress = mesh.fields["Stress"].values
    assert (stress[mesh.groups["top"]] > 0).all()
    clamped = mesh.groups["fixed"]
    assert stress[clamped].min() < 0
    # the highest at the clamped end
    assert abs(stress).argmax() in set(clamped.tolist())


def test_the_sidebar_colors_the_whole_beam_by_a_field_and_its_component() -> None:
    view = BeamMainView()
    assert view.beam.shown_field is None
    assert not view.controls.component.is_enabled
    view.controls.field.value_changed.emit("Displacement")
    assert (view.beam.shown_field, view.beam.shown_groups) == ("Displacement", [])
    assert view.controls.groups.selected == []
    assert view.controls.component.is_enabled
    view.controls.component.value_changed.emit(2)
    assert view.beam.shown_component == 2
    # the stress has one component: back to the magnitude, its own, around zero
    view.controls.field.value_changed.emit("Stress")
    assert view.beam.shown_component is None
    assert view.controls.component.value == -1
    assert not view.controls.component.is_enabled
    assert view.beam.color_scale == ColorScale.diverging()
    view.controls.field.value_changed.emit("")
    assert view.beam.shown_field is None
    assert view.beam.color_scale == ColorScale.sequential()


def test_the_sidebar_bends_the_beam_by_its_displacement_at_the_slider_s_scale() -> None:
    view = BeamMainView()
    assert view.beam.deformation is None
    assert not view.controls.scale.is_enabled
    view.controls.deformed.toggled.emit(True)  # noqa: FBT003 (the signal's argument)
    assert (view.beam.deformation, view.beam.deformation_scale) == ("Displacement", 20)
    assert view.controls.scale.is_enabled
    view.controls.scale.value_changed.emit(50)
    assert view.beam.deformation_scale == 50
    view.controls.deformed.toggled.emit(False)  # noqa: FBT003 (the signal's argument)
    assert view.beam.deformation is None
    assert not view.controls.scale.is_enabled
