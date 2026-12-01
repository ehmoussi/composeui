"""The mesh renderer, loaded only when an application shows a mesh with VTK."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from typing_extensions import Protocol, override

from composeui.core.view import MeshCamera, MeshView, OtherCells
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


class MeshViewLike(MeshColoringLike, Protocol):
    title: str
    description: str
    shown_groups: list[str]
    other_cells: OtherCells
    edges: bool
    camera: MeshCamera | None
    height: int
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
                "camera": self._refresh_camera,
                "height": self._refresh_height,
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
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))
        widget.canvas.setAccessibleName(value)

    def _refresh_coloring(
        self, name: str, view: MeshViewLike, widget: QMesh, value: object
    ) -> None:
        """Show the mesh and its field, with `value` for the view's field `name`."""
        shown = self._colorings.coloring(view, name, value)
        widget.show_mesh(
            shown.mesh, view.shown_groups, view.other_cells, shown.coloring, shown.scale
        )
        show_field_legend(widget.legend, shown)
        if name == "mesh" and view.camera is None:
            widget.set_camera(MeshView.fitted_camera(shown.mesh))

    def _refresh_shown_groups(self, view: MeshViewLike, widget: QMesh, value: list[str]) -> None:
        shown = self._colorings.coloring(view, "shown_groups", value)
        widget.show_mesh(shown.mesh, value, view.other_cells, shown.coloring, shown.scale)

    def _refresh_other_cells(self, view: MeshViewLike, widget: QMesh, value: OtherCells) -> None:
        shown = self._colorings.coloring(view, "other_cells", value)
        widget.show_mesh(shown.mesh, view.shown_groups, value, shown.coloring, shown.scale)

    @staticmethod
    def _refresh_description(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.canvas.setAccessibleDescription(value)

    @staticmethod
    def _refresh_edges(_view: MeshViewLike, widget: QMesh, value: bool) -> None:
        widget.set_edges(edges=value)

    @staticmethod
    def _refresh_camera(view: MeshViewLike, widget: QMesh, value: MeshCamera | None) -> None:
        widget.set_camera(MeshView.fitted_camera(view.mesh) if value is None else value)

    @staticmethod
    def _refresh_height(_view: MeshViewLike, widget: QMesh, value: int) -> None:
        widget.canvas.setFixedHeight(value)

    def _camera_moved(self) -> None:
        widget = self._rendered_object
        assert widget is not None
        with self.stop_refresh():
            self._view.camera = widget.camera()
        self._view.camera_changed.emit()
