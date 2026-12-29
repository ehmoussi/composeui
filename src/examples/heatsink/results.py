# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[pyside6,vtk,web]>=0.7", "numpy>=1.22", "typing-extensions>=4.12"]
# ///
"""Look at heat sinks in 3D: the temperature, the stress, the deformation, two side by side.

Run ``uv run results.py`` for Qt, or ``uv run results.py --backend web`` for the web. Textual has no
3D view.

The two results come with the script, which downloads those that are not beside it. The user can
open another VTU file: its cell arrays of 0s and 1s are its groups. ``thermal.py`` computed the
temperatures, and ``scripts/heat_sink_results.py`` the displacements, the stresses and the
files.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any, Optional
from urllib.request import urlretrieve

import numpy as np
from typing_extensions import override
from vtkmodules.vtkCommonCore import VTK_DOUBLE, VTK_FLOAT
from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridReader

import composeui as cui

FOLDER = Path(__file__).parent
FOLDER_URL = "https://raw.githubusercontent.com/ehmoussi/composeui/main/src/examples/heatsink/"
RESULTS = {"12 fins": "heat-sink-12-fins.vtu", "24 fins": "heat-sink-24-fins.vtu"}
#: a solver's field on each cell's nodes: VTK has none, so the file holds a component per corner
STRESS = "Von Mises stress (MPa)"
#: what colors the mesh: a field and its component, or its groups for no field
Color = tuple[str, Optional[int]]
GROUPS: Color = ("", None)


def read_result(_job: cui.Job[tuple[str, cui.Mesh]], name: str, file: str) -> tuple[str, cui.Mesh]:
    """Get the mesh of `file`, with its groups and its fields, under its `name`."""
    path = FOLDER / file
    if file in RESULTS.values() and not path.is_file():
        path = Path(urlretrieve(FOLDER_URL + file)[0])  # noqa: S310 (fixed HTTPS URL)
    reader = vtkXMLUnstructuredGridReader()
    reader.SetFileName(str(path))
    reader.Update()  # logs what is wrong, and raises nothing
    grid = reader.GetOutput()
    if not grid.GetNumberOfPoints():
        msg = f"{name} can't be read as a VTU file"
        raise ValueError(msg)
    data = grid.GetCellData()
    arrays = [data.GetArray(index) for index in range(data.GetNumberOfArrays())]
    groups = [
        array.GetName()
        for array in arrays
        if array is not None  # an array of text
        and array.GetDataType() not in (VTK_FLOAT, VTK_DOUBLE)
        and array.GetNumberOfComponents() == 1
        and array.GetRange() in ((0, 1), (1, 1))
    ]
    return name, on_corners(cui.Mesh.from_vtk(grid, groups=groups), STRESS)


def on_corners(mesh: cui.Mesh, name: str) -> cui.Mesh:
    """Get `mesh` with its field `name` of the cells, a component per corner, on the corners."""
    field = mesh.fields.get(name)
    if field is None or field.on is not cui.FieldLocation.CELLS:
        return mesh
    values, first, rows = field.values.reshape(len(field.values), -1), 0, []
    for cells in mesh.cells.values():  # numbered across the kinds of cells
        rows.append(values[first : first + len(cells), : cells.shape[1]].ravel())
        first += len(cells)
    corners = cui.MeshField(np.concatenate(rows), on=cui.FieldLocation.CORNERS)
    fields = {key: corners if key == name else value for key, value in mesh.fields.items()}
    return cui.Mesh(mesh.points, mesh.cells, mesh.groups, fields)


def colors(mesh: cui.Mesh) -> dict[str, Color]:
    """Get the choices of color: the groups, each field, and each component of a vector."""
    choices = {"Groups": GROUPS}
    for name, field in mesh.fields.items():
        choices[name] = (name, None)
        if len(field.component_names) > 1:
            choices.update({f"{name}, {c}": (name, i) for i, c in enumerate(field.component_names)})
    return choices


def deformation(mesh: cui.Mesh) -> Optional[str]:
    """Get the first vector of the points, such as a displacement, to deform the mesh by."""
    vectors = [
        name
        for name, field in mesh.fields.items()
        if field.on is cui.FieldLocation.POINTS and len(field.component_names) in (2, 3)
    ]
    return next(iter(vectors), None)


def value_range(
    meshes: list[cui.Mesh], color: Color, scale: cui.ColorScale
) -> Optional[tuple[float, float]]:
    """Get the range of `color` that `scale` takes in all the `meshes`: None for groups."""
    name, component = color
    shown = [
        mesh.fields[name].component_values(component) for mesh in meshes if name in mesh.fields
    ]
    values = np.concatenate([array for array in shown if array is not None] or [np.zeros(0)])
    if not np.isfinite(values).any():
        return None
    low = scale.usable_low(float(np.nanmin(values)), values)  # over 0 for a logarithm
    return None if low is None else (low, float(np.nanmax(values)))


def profile(mesh: cui.Mesh, group: str, color: Color) -> tuple[Any, Any]:
    """Get the heights of the points of `group`, and the mean of the field at each one."""
    numbers, first, points = mesh.groups[group], 0, []
    for cells in mesh.cells.values():  # numbered across the kinds of cells
        inside = numbers[(numbers >= first) & (numbers < first + len(cells))]
        points.append(cells[inside - first].ravel())
        first += len(cells)
    kept = np.unique(np.concatenate(points))
    name, component = color
    values = mesh.fields[name].values.reshape(len(mesh.points), -1)[kept]
    if component is None and values.shape[1] > 1:
        shown = np.linalg.norm(values, axis=1)
    else:
        shown = values[:, component or 0]
    heights, rows = np.unique(mesh.points[kept, 2].round(6), return_inverse=True)
    return heights, np.bincount(rows, shown) / np.bincount(rows)


@cui.define_view
class Controls(cui.SidebarView):
    result: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str],
        label="Result",
        values={name: name for name in RESULTS},
        value="12 fins",
    )
    compare: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str],
        label="Compare with",
        values={"Nothing": "", **{name: name for name in RESULTS}},
        value="",
    )
    upload: cui.FileUploadView = cui.child(
        cui.FileUploadView, extensions={"VTU": (".vtu",)}, browse_text="Open a VTU file"
    )
    color: cui.FormComboBoxView[Color] = cui.child(cui.FormComboBoxView[Color], label="Color by")
    group: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str], label="Group", values={"Whole part": ""}, value=""
    )
    other_cells: cui.FormComboBoxView[cui.OtherCells] = cui.child(
        cui.FormComboBoxView[cui.OtherCells],
        label="Other cells",
        values={
            "Transparent": cui.OtherCells.TRANSPARENT,
            "In grey": cui.OtherCells.SHOWN,
            "Hidden": cui.OtherCells.HIDDEN,
        },
        value=cui.OtherCells.TRANSPARENT,
    )
    edges: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Cell edges", is_checked=True)
    scale: cui.FormSliderView = cui.child(
        cui.FormSliderView, label="Deformation scale", minimum=0, maximum=500, step=10
    )
    colors: cui.ColorScaleForm = cui.child(cui.ColorScaleForm, initial=cui.ColorScale.rainbow())


@cui.define_view
class CameraButtons(cui.HorizontalView):
    front: cui.ButtonView = cui.child(
        cui.ButtonView, text="Front", variant=cui.ButtonVariant.SECONDARY
    )
    top: cui.ButtonView = cui.child(cui.ButtonView, text="Top", variant=cui.ButtonVariant.SECONDARY)
    iso: cui.ButtonView = cui.child(cui.ButtonView, text="Iso", variant=cui.ButtonVariant.SECONDARY)


@cui.define_view
class Parts(cui.HorizontalView):
    part: cui.MeshView = cui.child(
        cui.MeshView,
        description="The heat sink in 3D",
        height=460,
        orientation_axes=True,
    )
    other: cui.MeshView = cui.child(
        cui.MeshView,
        description="The heat sink compared",
        height=460,
        orientation_axes=True,
        is_visible=False,
    )


@cui.define_view
class HeatSinkResults(cui.DashboardView):
    app_title = "Heat sink results"
    has_file_menu = False  # nothing to save

    controls: Controls = cui.child(Controls, title="Display")
    status: cui.LabelView = cui.child(cui.LabelView)
    cameras: CameraButtons = cui.child(CameraButtons)
    parts: Parts = cui.child(Parts)
    chart: cui.ChartView = cui.child(cui.ChartView, x=cui.Axis("Height (mm)"), height=240)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # the result chosen last replaces the one being read, at once
        self.loader = self.jobs.task(read_result, debounce=0.0)
        self.loader.show_state(self.status, views=[self.cameras, self.parts])
        self.loader.finished.connect(self.show_result)
        self.comparer = self.jobs.task(read_result, debounce=0.0)
        self.comparer.finished.connect(self.show_compared)
        self.comparer.failed.connect(self.compare_nothing)
        self.controls.result.value_changed.connect(self.load)
        self.controls.compare.value_changed.connect(self.compare)
        self.controls.upload.uploaded.connect(self.open)
        self.cameras.front.clicked.connect(partial(self.look_from, cui.CameraPreset.FRONT))
        self.cameras.top.clicked.connect(partial(self.look_from, cui.CameraPreset.TOP))
        self.cameras.iso.clicked.connect(partial(self.look_from, cui.CameraPreset.ISO))
        # a part follows the camera that the user moves in the other: a camera set by code
        # emits nothing, so the two don't call each other back
        self.parts.part.camera_changed.connect(self.follow_part)
        self.parts.other.camera_changed.connect(self.follow_other)
        self.loaded.connect(self.load)  # as the app starts, and after a reload
        self.loaded.connect(self.compare)

    def open(self, file: cui.UploadedFile) -> None:
        result = self.controls.result
        result.value = None  # the file opened before leaves the list
        result.values = {name: name for name in [*RESULTS, file.name]}
        result.value = file.name
        self.load()

    def load(self) -> None:
        result, file = self.controls.result, self.controls.upload.file
        if result.value is None:  # after a reload, whose list lacks the user's own file
            result.value = "12 fins"
            self.parts.part.fit_camera()
        if file is not None and file.name == result.value:
            self.loader.start_latest(file.name, str(file.path))
        else:
            self.loader.start_latest(result.value, RESULTS[result.value])

    def compare(self) -> None:
        compared = self.controls.compare.value
        if compared:
            self.comparer.start_latest(compared, RESULTS[compared])
        else:
            self.parts.other.is_visible = False
            self.parts.other.mesh = None

    def compare_nothing(self) -> None:
        """Show the first part alone, as after a comparison that can't be read."""
        self.controls.compare.value = ""
        self.compare()

    def show_result(self, result: tuple[str, cui.Mesh]) -> None:
        part = self.parts.part
        part.title, mesh = result
        part.deformation = deformation(mesh)
        # the same color and group as before when the new result has them
        color, group = self.controls.color, self.controls.group
        choices = colors(mesh)
        first = (next(iter(mesh.fields), ""), None)  # the first field, else the groups
        kept = color.value if color.value in choices.values() else first
        color.value = None
        color.values = choices
        color.value = kept
        if group.value not in mesh.groups:
            group.value = ""
        group.values = {"Whole part": "", **{name: name for name in mesh.groups}}
        is_elsewhere = part.mesh is not None and part.mesh.bounds() != mesh.bounds()
        part.mesh = mesh
        if is_elsewhere:  # the camera that the user moved would miss the new part
            part.fit_camera()
            self.follow_part()

    def show_compared(self, result: tuple[str, cui.Mesh]) -> None:
        if result[0] != self.controls.compare.value:  # read before the user chose "Nothing"
            return
        other = self.parts.other
        other.title, other.mesh = result
        other.deformation = deformation(other.mesh)
        other.camera = self.parts.part.camera
        other.is_visible = True

    def look_from(self, side: cui.CameraPreset) -> None:
        self.parts.part.camera = self.parts.other.camera = side

    def follow_part(self) -> None:
        self.parts.other.camera = self.parts.part.camera

    def follow_other(self) -> None:
        self.parts.part.camera = self.parts.other.camera

    @cui.reactive
    def show_part(self) -> None:
        controls, part, other = self.controls, self.parts.part, self.parts.other
        color, group = controls.color.value or GROUPS, controls.group.value
        for view in (part, other):
            view.shown_field, view.shown_component = color[0] or None, color[1]
            groups = [*view.mesh.groups] if view.mesh is not None else []
            if group or color != GROUPS:  # the group chosen, or the whole part when it has none
                groups = [group] if group in groups else []
            view.shown_groups = groups  # set once: Qt makes the surface again at each new value
            view.other_cells = controls.other_cells.value or cui.OtherCells.TRANSPARENT
            view.edges = controls.edges.is_checked
            view.deformation_scale = controls.scale.value
            view.color_scale = controls.colors.scale

    @cui.reactive
    def show_range(self) -> None:
        """Give the two parts the same colors for the same values."""
        color, part, other = self.controls.color.value or GROUPS, self.parts.part, self.parts.other
        meshes = [view.mesh for view in (part, other) if view.mesh is not None]
        part.field_range = other.field_range = (
            value_range(meshes, color, self.controls.colors.scale)
            if other.mesh is not None
            else None
        )

    @cui.reactive
    def show_profile(self) -> None:
        color, group, mesh = self.controls.color, self.controls.group.value, self.parts.part.mesh
        field = mesh.fields.get(color.value[0]) if mesh is not None and color.value else None
        is_on_points = field is not None and field.on is cui.FieldLocation.POINTS
        self.chart.is_visible = self.loader.has_result and bool(group) and is_on_points
        if mesh is not None and color.value and group and self.chart.is_visible:
            label = next(name for name, value in color.values.items() if value == color.value)
            self.chart.title = f"{group}: {label}"
            self.chart.y = cui.Axis(label)
            self.chart.series = [cui.Series.line(group, *profile(mesh, group, color.value))]


def main() -> None:
    cui.run(HeatSinkResults, default_backend=cui.RendererType.QT)


if __name__ == "__main__":
    main()
