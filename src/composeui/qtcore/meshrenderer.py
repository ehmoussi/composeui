"""The mesh renderer, loaded only when an application shows a mesh with VTK."""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from qtpy.QtWidgets import QFileDialog
from typing_extensions import Protocol, override

from composeui.core._views.meshes import mesh_fit
from composeui.core.chartimage import image_name
from composeui.core.view import CameraPreset, MeshCamera, OtherCells
from composeui.qtcore._renderers.graphics import (
    MESH_COLORING_FIELDS,
    MeshColoringLike,
    MeshColorings,
    show_field_legend,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qmesh import QMesh

if TYPE_CHECKING:
    from composeui.core.signal import SignalNoArgs
    from composeui.qtcore.widgets.qenlarger import QEnlarger

_LOGGER = logging.getLogger("COMPOSEUI")
#: the least height of a mesh that fills its column, in pixels: the web's 16rem
_FILLED_MIN_HEIGHT = 256


class MeshViewLike(MeshColoringLike, Protocol):
    title: str
    description: str
    shown_groups: list[str]
    other_cells: OtherCells
    edges: bool
    edge_width: float
    edge_color: str
    orientation_axes: bool
    camera: MeshCamera | CameraPreset | None
    height: int
    save_image_text: str
    camera_changed: SignalNoArgs


class QtMeshRenderer(QtWidgetRenderer[MeshViewLike, QMesh]):
    def __init__(self, view: MeshViewLike) -> None:
        super().__init__(view)
        self._colorings = MeshColorings()
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "description": self._refresh_description,
                "edges": self._refresh_edges,
                "edge_width": self._refresh_edge_width,
                "edge_color": self._refresh_edge_color,
                "orientation_axes": self._refresh_orientation_axes,
                "camera": self._refresh_camera,
                "height": self._refresh_height,
                "save_image_text": self._refresh_save_image_text,
                "shown_groups": self._refresh_shown_groups,
                "other_cells": self._refresh_other_cells,
                **{
                    name: functools.partial(self._refresh_coloring, name)
                    for name in MESH_COLORING_FIELDS
                },
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widget = self._rendered_object = QMesh()
            self._connect(widget.camera_moved, self._camera_moved)
            self._connect(widget.save_image_button.clicked, self._save_image)
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))
        widget.canvas.setAccessibleName(value)

    def _refresh_coloring(
        self, name: str, view: MeshViewLike, widget: QMesh, value: object
    ) -> None:
        """Show the mesh and its field, with `value` for the view's field `name`.

        A fitted camera fits the new mesh, and the shown groups and other cells too below: the view
        holds the field's value only once its renderer refreshed it.
        """
        shown = self._colorings.coloring(view, name, value)
        widget.show_mesh(
            shown.mesh, view.shown_groups, view.other_cells, shown.coloring, shown.scale
        )
        show_field_legend(widget.legend, shown)
        if name == "mesh" and not isinstance(view.camera, MeshCamera):
            widget.set_fit(mesh_fit(shown.mesh, view.shown_groups, view.other_cells, view.camera))

    def _refresh_shown_groups(self, view: MeshViewLike, widget: QMesh, value: list[str]) -> None:
        shown = self._colorings.coloring(view, "shown_groups", value)
        widget.show_mesh(shown.mesh, value, view.other_cells, shown.coloring, shown.scale)
        if not isinstance(view.camera, MeshCamera):
            widget.set_fit(mesh_fit(shown.mesh, value, view.other_cells, view.camera))

    def _refresh_other_cells(self, view: MeshViewLike, widget: QMesh, value: OtherCells) -> None:
        shown = self._colorings.coloring(view, "other_cells", value)
        widget.show_mesh(shown.mesh, view.shown_groups, value, shown.coloring, shown.scale)
        if not isinstance(view.camera, MeshCamera):
            widget.set_fit(mesh_fit(shown.mesh, view.shown_groups, value, view.camera))

    @staticmethod
    def _refresh_description(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.canvas.setAccessibleDescription(value)

    @staticmethod
    def _refresh_edges(_view: MeshViewLike, widget: QMesh, value: bool) -> None:
        widget.set_edges(edges=value)

    @staticmethod
    def _refresh_edge_width(view: MeshViewLike, widget: QMesh, value: float) -> None:
        widget.set_edge_look(value, view.edge_color)

    @staticmethod
    def _refresh_edge_color(view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.set_edge_look(view.edge_width, value)

    @staticmethod
    def _refresh_orientation_axes(_view: MeshViewLike, widget: QMesh, value: bool) -> None:
        widget.set_orientation_axes(shown=value)

    @staticmethod
    def _refresh_camera(
        view: MeshViewLike, widget: QMesh, value: MeshCamera | CameraPreset | None
    ) -> None:
        if isinstance(value, MeshCamera):
            widget.set_camera(value)
        else:
            widget.set_fit(mesh_fit(view.mesh, view.shown_groups, view.other_cells, value))

    @override
    def fill(self) -> None:
        super().fill()
        assert self._rendered_object is not None
        self._rendered_object.fill(_FILLED_MIN_HEIGHT)

    def _refresh_height(self, _view: MeshViewLike, widget: QMesh, value: int) -> None:
        if not self.fills:
            widget.set_canvas_height(value)

    @override
    def _place_enlarge_button(self, enlarger: QEnlarger) -> None:
        assert self._rendered_object is not None
        enlarger.place_button(self._rendered_object.header.addWidget)

    @override
    def _grow(self, *, grows: bool) -> None:
        widget = self._rendered_object
        assert widget is not None
        if self.fills:
            return  # its canvas takes the room that the others leave already
        if grows:
            widget.fill(widget.canvas.height())
        else:
            widget.set_canvas_height(self._view.height)

    @staticmethod
    def _refresh_save_image_text(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.save_image_button.setText(value)

    def _save_image(self) -> None:
        """Ask where to save the view's image, as a PNG file, and save it."""
        widget, view = self._rendered_object, self._view
        assert widget is not None
        path, _chosen = QFileDialog.getSaveFileName(
            widget, view.save_image_text, image_name(view.title, "png", "mesh"), "PNG (*.png)"
        )
        if path == "":
            return
        filepath = Path(path)
        if filepath.suffix.lower() != ".png":
            filepath = filepath.with_name(f"{filepath.name}.png")
        if not widget.image().save(str(filepath)):  # its suffix: PNG
            _LOGGER.warning("Cannot save the mesh view's image to %s", filepath)

    def _camera_moved(self) -> None:
        widget = self._rendered_object
        assert widget is not None
        with self.stop_refresh():
            self._view.camera = widget.camera()
        self._view.camera_changed.emit()
