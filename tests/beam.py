"""A cantilever beam of hexahedra in a mesh view: the app that the mesh view's tests render.

The sidebar picks how the other cells show and the edges, fits the beam, and shows the camera
that the user's move leaves. The beam has its displacement on its points and its bending stress on
its cells' corners.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from typing_extensions import override

from composeui.core.dashboard import DashboardView
from composeui.core.view import (
    ButtonView,
    CellType,
    CheckBoxView,
    FieldLocation,
    FormComboBoxView,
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
    other_cells: FormComboBoxView[OtherCells] = child(
        FormComboBoxView,
        label="Other cells",
        values={
            "Transparent": OtherCells.TRANSPARENT,
            "In grey": OtherCells.SHOWN,
            "Hidden": OtherCells.HIDDEN,
        },
        value=OtherCells.TRANSPARENT,
    )
    edges: CheckBoxView = child(CheckBoxView, text="Cell edges", is_checked=True)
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
        self.beam.mesh = beam(20)
        self.controls.other_cells.value_changed.connect(self._show_other_cells)
        self.controls.edges.toggled.connect(self._show_edges)
        self.controls.fit.clicked.connect(self._fit)
        self.beam.camera_changed.connect(self._show_camera)

    def _show_other_cells(self, value: Optional[OtherCells]) -> None:
        assert value is not None  # the list has no empty choice
        self.beam.other_cells = value

    def _show_edges(self, is_checked: bool) -> None:
        self.beam.edges = is_checked

    def _fit(self) -> None:
        self.beam.camera = None
        self.controls.camera.text = "Fitted to the beam"

    def _show_camera(self) -> None:
        camera = self.beam.camera
        assert isinstance(camera, MeshCamera)  # a user's move sets the camera it ends on
        x, y, z = camera.position
        self.controls.camera.text = f"Camera at ({x:.1f}, {y:.1f}, {z:.1f})"


def banded_square(on: FieldLocation) -> Mesh:
    """Get a flat square of 3 quads side by side, with a field "Level" from 0 to 3 along x.

    On the points, the level grows evenly. On the cells and on their corners, it is 0, 1 and 3 in
    each quad: 1 is the edge between the first and the second of 3 bands.
    """
    points = [[x, y, 0] for x in range(4) for y in (0, 3)]
    quads = [[2 * x, 2 * x + 2, 2 * x + 3, 2 * x + 1] for x in range(3)]
    if on is FieldLocation.POINTS:
        values = [x for x in range(4) for _ in range(2)]
    else:
        values = [x for x in (0, 1, 3) for _ in range(1 if on is FieldLocation.CELLS else 4)]
    return Mesh(points, {CellType.QUAD: quads}, fields={"Level": MeshField(values, on=on)})
