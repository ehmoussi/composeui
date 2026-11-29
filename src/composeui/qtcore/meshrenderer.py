"""The mesh renderer, loaded only when an application shows a mesh with VTK."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import Protocol, override

from composeui.core.renderer import ViewLike
from composeui.core.view import Mesh, MeshCamera, MeshView, OtherCells
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qmesh import QMesh

if TYPE_CHECKING:
    from composeui.core.signal import SignalNoArgs


class MeshViewLike(ViewLike, Protocol):
    title: str
    mesh: Mesh | None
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
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "mesh": self._refresh_mesh,
                "description": self._refresh_description,
                "shown_groups": self._refresh_shown_groups,
                "other_cells": self._refresh_other_cells,
                "edges": self._refresh_edges,
                "camera": self._refresh_camera,
                "height": self._refresh_height,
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

    @staticmethod
    def _refresh_mesh(view: MeshViewLike, widget: QMesh, value: Mesh | None) -> None:
        widget.show_mesh(value, view.shown_groups, view.other_cells)
        if view.camera is None:
            widget.set_camera(MeshView.fitted_camera(value))

    @staticmethod
    def _refresh_description(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.canvas.setAccessibleDescription(value)

    @staticmethod
    def _refresh_shown_groups(view: MeshViewLike, widget: QMesh, value: list[str]) -> None:
        widget.show_mesh(view.mesh, value, view.other_cells)

    @staticmethod
    def _refresh_other_cells(view: MeshViewLike, widget: QMesh, value: OtherCells) -> None:
        widget.show_mesh(view.mesh, view.shown_groups, value)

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
