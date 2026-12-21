# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[pyside6,vtk,web]>=0.5", "numpy>=1.22", "typing-extensions>=4.12"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "ebbb54db838bb574273b841c7b69fa537561f59d"
# ///
"""Look at the temperature of a heat sink in 3D, and how the heat deforms it.

Run ``uv run results.py`` for Qt, or ``uv run results.py --backend web`` for the web. Textual has no
3D view.

The two results come with the script, which downloads those that are not beside it. The user can
open another VTU file: its cell arrays of 0s and 1s are its groups. ``thermal.py`` computed the
temperatures, and ``scripts/heat_sink_results.py`` the displacements and the files.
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
    return name, cui.Mesh.from_vtk(grid, groups=groups)


def colors(mesh: cui.Mesh) -> dict[str, Color]:
    """Get the choices of color: the groups, each field, and each component of a vector."""
    choices = {"Groups": GROUPS}
    for name, field in mesh.fields.items():
        choices[name] = (name, None)
        if len(field.component_names) > 1:
            choices.update({f"{name}, {c}": (name, i) for i, c in enumerate(field.component_names)})
    return choices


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


@cui.define_view
class CameraButtons(cui.HorizontalView):
    front: cui.ButtonView = cui.child(
        cui.ButtonView, text="Front", variant=cui.ButtonVariant.SECONDARY
    )
    top: cui.ButtonView = cui.child(cui.ButtonView, text="Top", variant=cui.ButtonVariant.SECONDARY)
    iso: cui.ButtonView = cui.child(cui.ButtonView, text="Iso", variant=cui.ButtonVariant.SECONDARY)


@cui.define_view
class HeatSinkResults(cui.DashboardView):
    app_title = "Heat sink results"
    has_file_menu = False  # nothing to save

    controls: Controls = cui.child(Controls, title="Display")
    status: cui.LabelView = cui.child(cui.LabelView)
    cameras: CameraButtons = cui.child(CameraButtons)
    part: cui.MeshView = cui.child(
        cui.MeshView,
        description="The heat sink in 3D",
        color_scale=cui.ColorScale.rainbow(),
        height=460,
        orientation_axes=True,
    )
    chart: cui.ChartView = cui.child(cui.ChartView, x=cui.Axis("Height (mm)"), height=240)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # the result chosen last replaces the one being read, at once
        self.loader = self.jobs.task(read_result, debounce=0.0)
        self.loader.show_state(self.status, views=[self.cameras, self.part])
        self.loader.finished.connect(self.show_result)
        self.controls.result.value_changed.connect(self.load)
        self.controls.upload.uploaded.connect(self.open)
        self.cameras.front.clicked.connect(partial(self.look_from, cui.CameraPreset.FRONT))
        self.cameras.top.clicked.connect(partial(self.look_from, cui.CameraPreset.TOP))
        self.cameras.iso.clicked.connect(partial(self.look_from, cui.CameraPreset.ISO))
        self.loaded.connect(self.load)  # as the app starts, and after a reload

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
            self.part.fit_camera()
        if file is not None and file.name == result.value:
            self.loader.start_latest(file.name, str(file.path))
        else:
            self.loader.start_latest(result.value, RESULTS[result.value])

    def show_result(self, result: tuple[str, cui.Mesh]) -> None:
        self.part.title, mesh = result
        vectors = [
            name
            for name, field in mesh.fields.items()
            if field.on is cui.FieldLocation.POINTS and len(field.component_names) in (2, 3)
        ]
        self.part.deformation = next(iter(vectors), None)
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
        is_elsewhere = self.part.mesh is not None and self.part.mesh.bounds() != mesh.bounds()
        self.part.mesh = mesh
        if is_elsewhere:  # the camera that the user moved would miss the new part
            self.part.fit_camera()

    def look_from(self, side: cui.CameraPreset) -> None:
        self.part.camera = side

    @cui.reactive
    def show_part(self) -> None:
        controls, part = self.controls, self.part
        color, group = controls.color.value or GROUPS, controls.group.value
        part.shown_field, part.shown_component = color[0] or None, color[1]
        groups = [group] if group else []
        if color == GROUPS and not group and part.mesh is not None:
            groups = [*part.mesh.groups]
        part.shown_groups = groups  # set once: Qt makes the surface again at each new value
        part.other_cells = controls.other_cells.value or cui.OtherCells.TRANSPARENT
        part.edges = controls.edges.is_checked
        part.deformation_scale = controls.scale.value

    @cui.reactive
    def show_profile(self) -> None:
        color, group, mesh = self.controls.color, self.controls.group.value, self.part.mesh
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
