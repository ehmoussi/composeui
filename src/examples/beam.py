"""Look at a cantilever beam in 3D: `python -m examples.beam` (Qt).

A beam of hexahedra, clamped at x = 0 and loaded at its free end, in a mesh view. The sidebar
picks the groups to show in color, and how the other cells show: in a transparent grey, in an
opaque one, or not at all. It also turns the cells' edges on and off, and changes the beam's
length, which makes a new mesh: the view fits it unless the user moved the camera. The user
rotates the beam with the left button, pans with the middle one and zooms with the wheel; the
sidebar shows the camera once the move ends, and fits the beam again on a click. Qt and the web
draw the mesh, with the `vtk` extra on Qt and the `mesh` extra on the web.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from typing_extensions import override

from composeui.core.application import run
from composeui.core.dashboard import DashboardView
from composeui.core.registry import RendererType
from composeui.core.view import (
    ButtonView,
    CellType,
    CheckBoxView,
    LabelRowComboBoxView,
    LabelRowMultiComboBoxView,
    LabelRowSliderView,
    LabelView,
    Mesh,
    MeshView,
    OtherCells,
    SidebarView,
    child,
    define_view,
)

#: the beam's cross-section, in cells: 4 by 4
WIDTH = HEIGHT = 4
#: a hexahedron's corners, in VTK's order, as (dx, dy, dz) from its first corner
_CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]


def beam(length: int) -> Mesh:
    """Get a beam of `length` by 4 by 4 unit cubes along x, with its groups.

    "fixed" is the slice of cells at x = 0, where the beam is clamped; "load" the slice at
    its free end; "top" the layer of cells along its top.
    """
    nx, ny, nz = length + 1, WIDTH + 1, HEIGHT + 1
    x, y, z = np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij")
    points = np.column_stack([x.ravel(), y.ravel(), z.ravel()]).astype(float)

    i, j, k = (
        axis.ravel()
        for axis in np.meshgrid(*map(np.arange, (length, WIDTH, HEIGHT)), indexing="ij")
    )
    hexahedra = np.column_stack([((i + dx) * ny + j + dy) * nz + k + dz for dx, dy, dz in _CORNERS])
    numbers = np.arange(len(hexahedra))
    return Mesh(
        points,
        {CellType.HEXAHEDRON: hexahedra},
        {
            "fixed": numbers[i == 0],
            "load": numbers[i == length - 1],
            "top": numbers[k == HEIGHT - 1],
        },
    )


@define_view
class BeamControls(SidebarView):
    groups: LabelRowMultiComboBoxView[str] = child(
        LabelRowMultiComboBoxView,
        label="Groups",
        values={"Fixed end": "fixed", "Loaded end": "load", "Top layer": "top"},
        selected=["fixed", "load"],
    )
    other_cells: LabelRowComboBoxView[OtherCells] = child(
        LabelRowComboBoxView,
        label="Other cells",
        values={
            "Transparent": OtherCells.TRANSPARENT,
            "In grey": OtherCells.SHOWN,
            "Hidden": OtherCells.HIDDEN,
        },
        value=OtherCells.TRANSPARENT,
    )
    edges: CheckBoxView = child(CheckBoxView, text="Cell edges", is_checked=True)
    length: LabelRowSliderView = child(
        LabelRowSliderView, label="Cells along the beam", minimum=4, maximum=60, value=20
    )
    fit: ButtonView = child(ButtonView, text="Fit the beam")
    camera: LabelView = child(LabelView, text="Rotate the beam to see the camera here")


@define_view
class BeamMainView(DashboardView):
    app_title = "Cantilever beam"

    controls: BeamControls = child(BeamControls, title="Beam")
    beam: MeshView = child(
        MeshView,
        title="Cantilever beam",
        description="A beam of hexahedra, clamped at x = 0 and loaded at its free end",
        shown_groups=["fixed", "load"],
        height=600,
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.beam.mesh = beam(self.controls.length.value)
        self.controls.groups.selected_changed.connect(self._show_groups)
        self.controls.other_cells.value_changed.connect(self._show_other_cells)
        self.controls.edges.toggled.connect(self._show_edges)
        self.controls.length.value_changed.connect(self._change_length)
        self.controls.fit.clicked.connect(self._fit)
        self.beam.camera_changed.connect(self._show_camera)

    def _show_groups(self, selected: list[str]) -> None:
        # no group checked: the whole beam, in one color
        self.beam.shown_groups = list(selected)

    def _show_other_cells(self, value: Optional[OtherCells]) -> None:
        assert value is not None  # the list has no empty choice
        self.beam.other_cells = value

    def _show_edges(self, is_checked: bool) -> None:
        self.beam.edges = is_checked

    def _change_length(self, length: int) -> None:
        self.beam.mesh = beam(length)  # a new mesh: the view fits it unless the user moved

    def _fit(self) -> None:
        self.beam.camera = None
        self.controls.camera.text = "Fitted to the beam"

    def _show_camera(self) -> None:
        camera = self.beam.camera
        assert camera is not None
        x, y, z = camera.position
        self.controls.camera.text = f"Camera at ({x:.1f}, {y:.1f}, {z:.1f})"


def main() -> None:
    run(BeamMainView, default_backend=RendererType.QT)


if __name__ == "__main__":
    main()
