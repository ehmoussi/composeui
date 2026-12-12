"""Look at a cantilever beam in 3D: `python -m examples.beam` (Qt).

A beam of hexahedra, clamped at x = 0 and loaded at its free end, in a mesh view. The sidebar
picks the groups to show in color, and how the other cells show: in a transparent grey, in an
opaque one, or not at all. It also turns the cells' edges on and off, and changes the beam's
length, which makes a new mesh: the view fits it unless the user moved the camera. It colors
the beam by a field instead of its groups: the displacement of its points under the load, by
component or its magnitude, or the bending stress at its cells' corners, through a diverging
scale. It shows the beam bent by the displacement, magnified by a slider's scale: the sag of its
tip, a fraction of a cell, grows to a few cells. The user rotates the beam with the left button,
pans with the middle one and zooms with the wheel; the sidebar shows the camera once the move
ends, and fits the beam again on a click. Qt and the web draw the mesh, with the `vtk` extra on Qt
and the `mesh` extra on the web.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from typing_extensions import override

from composeui.core.application import run
from composeui.core.colorscale import ColorScale
from composeui.core.dashboard import DashboardView
from composeui.core.registry import RendererType
from composeui.core.view import (
    ButtonView,
    CellType,
    CheckBoxView,
    FieldLocation,
    LabelRowComboBoxView,
    LabelRowMultiComboBoxView,
    LabelRowSliderView,
    LabelView,
    Mesh,
    MeshCamera,
    MeshField,
    MeshView,
    OtherCells,
    SidebarView,
    child,
    define_view,
)

#: the beam's cross-section, in cells: 4 by 4
WIDTH = HEIGHT = 4
#: the deflection of the beam's free end, as a share of its length; the bending stress at the
#: top of its clamped end, in MPa
TIP_DEFLECTION = 0.01
ROOT_STRESS = 120.0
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
        _fields(points, hexahedra, length),
    )


def _fields(points: Any, hexahedra: Any, length: int) -> dict[str, MeshField]:
    """Get the beam's fields under a load down at its free end, as beam theory gives them.

    "Displacement" is on the points: the beam bends down, and its sections turn with it.
    "Stress" is on the cells' corners, as a solver's ELNO field: the bending stress along x, in
    tension above the beam's middle and in compression below it, highest at the clamped end.
    Each cell takes it at its own middle along x: from one cell to the next, it jumps.
    """
    x, z = points[:, 0], points[:, 2] - HEIGHT / 2
    tip = TIP_DEFLECTION * length
    # w(x) = -tip x² (3L - x) / (2L³), and the sections turn by its slope
    sag = -tip * x**2 * (3 * length - x) / (2 * length**3)
    slope = -tip * 3 * x * (2 * length - x) / (2 * length**3)
    displacement = np.column_stack([-z * slope, np.zeros_like(x), sag])
    corners = points[hexahedra]  # a row per cell, its corners' x, y and z
    above = (corners[:, :, 2] - HEIGHT / 2) / (HEIGHT / 2)  # -1 at the bottom, 1 at the top
    middle = corners[:, :, 0].mean(axis=1, keepdims=True)
    # a row per corner of each cell, the cells in turn
    stress = (ROOT_STRESS * above * (length - middle) / length).ravel()
    return {
        "Displacement": MeshField(
            displacement, on=FieldLocation.POINTS, component_names=["DX", "DY", "DZ"]
        ),
        "Stress": MeshField(stress, on=FieldLocation.CORNERS),
    }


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
    field: LabelRowComboBoxView[str] = child(
        LabelRowComboBoxView,
        label="Color by",
        values={"Groups": "", "Displacement": "Displacement", "Stress": "Stress"},
        value="",
    )
    #: -1: the magnitude, which a combo box can't give as None beside the components
    component: LabelRowComboBoxView[int] = child(
        LabelRowComboBoxView,
        label="Component",
        values={"Magnitude": -1, "DX": 0, "DY": 1, "DZ": 2},
        value=-1,
        is_enabled=False,
    )
    deformed: CheckBoxView = child(CheckBoxView, text="Deformed")
    #: what the displacement is multiplied by: the tip sags by a hundredth of the beam's length
    scale: LabelRowSliderView = child(
        LabelRowSliderView,
        label="Deformation scale",
        minimum=1,
        maximum=100,
        value=20,
        is_enabled=False,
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
        deformation_scale=20,
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.beam.mesh = beam(self.controls.length.value)
        self.controls.groups.selected_changed.connect(self._show_groups)
        self.controls.other_cells.value_changed.connect(self._show_other_cells)
        self.controls.edges.toggled.connect(self._show_edges)
        self.controls.length.value_changed.connect(self._change_length)
        self.controls.field.value_changed.connect(self._show_field)
        self.controls.component.value_changed.connect(self._show_component)
        self.controls.deformed.toggled.connect(self._deform)
        self.controls.scale.value_changed.connect(self._scale_deformation)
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

    def _show_field(self, value: Optional[str]) -> None:
        field = value or None  # "Groups": the groups' colors
        self.beam.shown_field = field
        if field is not None:
            # the whole beam: a field colors the cells of the shown groups only
            self.controls.groups.selected = []
            self.beam.shown_groups = []
        # the stress has one component: the displacement's would show the beam in grey
        self.controls.component.value = -1
        self.controls.component.is_enabled = field == "Displacement"
        self.beam.shown_component = None
        # the stress around zero: blue in compression, red in tension
        self.beam.color_scale = (
            ColorScale.diverging() if field == "Stress" else ColorScale.sequential()
        )

    def _show_component(self, value: Optional[int]) -> None:
        self.beam.shown_component = None if value is None or value < 0 else value

    def _deform(self, is_checked: bool) -> None:
        self.beam.deformation = "Displacement" if is_checked else None
        self.controls.scale.is_enabled = is_checked

    def _scale_deformation(self, scale: int) -> None:
        self.beam.deformation_scale = scale

    def _fit(self) -> None:
        self.beam.camera = None
        self.controls.camera.text = "Fitted to the beam"

    def _show_camera(self) -> None:
        camera = self.beam.camera
        assert isinstance(camera, MeshCamera)  # a user's move sets the camera it ends on
        x, y, z = camera.position
        self.controls.camera.text = f"Camera at ({x:.1f}, {y:.1f}, {z:.1f})"


def main() -> None:
    run(BeamMainView, default_backend=RendererType.QT)


if __name__ == "__main__":
    main()
