"""The mesh renderer, loaded only when an application shows a mesh with VTK."""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from qtpy.QtWidgets import QFileDialog
from typing_extensions import Protocol, override

from composeui.core._views.meshes import MeshDisplacements, MeshHoverText, mesh_fit, mesh_pick
from composeui.core.backend import take_fields
from composeui.core.chartimage import image_name
from composeui.core.view import (
    CameraPreset,
    CameraSide,
    MeshCamera,
    OtherCells,
    UndeformedEdges,
    UndeformedSurface,
)
from composeui.qtcore._renderers.graphics import (
    MESH_COLORING_FIELDS,
    MeshColoringLike,
    MeshColorings,
    show_field_legend,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qmesh import QMesh
from composeui.qtcore.widgets.qplaintext import plain_title

if TYPE_CHECKING:
    from composeui.core.backend import SignalNoArgs
    from composeui.core.signal import Signal
    from composeui.core.view import MeshPick
    from composeui.qtcore.widgets.qenlarger import QEnlarger
    from composeui.qtcore.widgets.qmesh import MeshHit

_LOGGER = logging.getLogger("COMPOSEUI")
#: the least height of a mesh that fills its column, in pixels: the web's 16rem
_FILLED_MIN_HEIGHT = 256
#: the view's fields that change which cells show, or where, which a fitted camera fits
_FITTED_FIELDS = ("mesh", "shown_groups", "other_cells", "deformation", "deformation_scale")


class MeshViewLike(MeshColoringLike, Protocol):
    title: str
    description: str
    shown_groups: list[str]
    other_cells: OtherCells
    edges: bool
    edge_width: float
    edge_color: str
    orientation_axes: bool
    deformation: str | None
    deformation_scale: float
    undeformed: UndeformedEdges | UndeformedSurface | None
    camera: MeshCamera | CameraPreset | CameraSide | None
    height: int
    save_image_text: str
    camera_changed: SignalNoArgs
    clicked: Signal[MeshPick]
    hover_texts: dict[str, str]


class QtMeshRenderer(QtWidgetRenderer[MeshViewLike, QMesh]):
    def __init__(self, view: MeshViewLike) -> None:
        super().__init__(view)
        self._colorings = MeshColorings()
        self._displacements = MeshDisplacements()
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "description": self._refresh_description,
                "edges": self._refresh_edges,
                "edge_width": self._refresh_edge_width,
                "edge_color": self._refresh_edge_color,
                "orientation_axes": self._refresh_orientation_axes,
                "undeformed": self._refresh_undeformed,
                "camera": self._refresh_camera,
                "height": self._refresh_height,
                "save_image_text": self._refresh_save_image_text,
                "hover_texts": self._refresh_hover_texts,
                "value_format": self._refresh_value_format,
                **{
                    name: functools.partial(self._refresh_shown, name)
                    for name in (
                        *MESH_COLORING_FIELDS,
                        "shown_groups",
                        "other_cells",
                        "deformation",
                        "deformation_scale",
                    )
                },
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            widget = self._rendered_object = QMesh()
            self._connect(widget.camera_moved, self._camera_moved)
            self._connect(widget.clicked, self._clicked)
            self._connect(widget.rested, self._tell)
            self._connect(widget.save_image_button.clicked, self._save_image)
            widget.put_camera_back = self._put_camera_back
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MeshViewLike, widget: QMesh, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))
        widget.canvas.setAccessibleName(value)

    def _refresh_shown(self, name: str, view: MeshViewLike, widget: QMesh, value: object) -> None:
        """Show the mesh, its field and its deformation, with `value` for the view's field `name`.

        The view holds the value only once its renderer refreshed it. A fitted camera fits the
        cells shown, as the deformation moves them.
        """
        shown = self._colorings.coloring(view, name, value)
        groups, other_cells = view.shown_groups, view.other_cells
        deformation, deformation_scale = view.deformation, view.deformation_scale
        if name == "shown_groups":
            assert isinstance(value, list)
            groups = value
        elif name == "other_cells":
            assert isinstance(value, OtherCells)
            other_cells = value
        elif name == "deformation":
            assert value is None or isinstance(value, str)
            deformation = value
        elif name == "deformation_scale":
            # before the view's converter: a number of any kind
            assert isinstance(value, (int, float))
            deformation_scale = float(value)
        displacement = self._displacements.displacement(shown.mesh, deformation)
        widget.show_mesh(
            shown.mesh,
            groups,
            other_cells,
            shown.coloring,
            shown.scale,
            displacement,
            deformation_scale,
        )
        show_field_legend(widget.legend, shown, view.value_format)
        if name in _FITTED_FIELDS and not isinstance(view.camera, MeshCamera):
            move = self._displacements.move(
                shown.mesh,
                deformation,
                deformation_scale,
                fits_undeformed=view.undeformed is not None,
            )
            widget.set_fit(mesh_fit(shown.mesh, groups, other_cells, view.camera, move))

    def _refresh_value_format(self, view: MeshViewLike, widget: QMesh, value: str) -> None:
        shown = self._colorings.coloring(view, "value_format", value)
        show_field_legend(widget.legend, shown, value)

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

    def _refresh_camera(
        self,
        view: MeshViewLike,
        widget: QMesh,
        value: MeshCamera | CameraPreset | CameraSide | None,
    ) -> None:
        if isinstance(value, MeshCamera):
            widget.set_camera(value)
        else:
            self._fit_side(view, widget, value, fits_undeformed=view.undeformed is not None)

    def _fit_side(
        self,
        view: MeshViewLike,
        widget: QMesh,
        side: CameraPreset | CameraSide | None,
        *,
        fits_undeformed: bool,
    ) -> None:
        move = self._displacements.move(
            view.mesh, view.deformation, view.deformation_scale, fits_undeformed=fits_undeformed
        )
        widget.set_fit(mesh_fit(view.mesh, view.shown_groups, view.other_cells, side, move))

    def _refresh_undeformed(
        self,
        view: MeshViewLike,
        widget: QMesh,
        value: UndeformedEdges | UndeformedSurface | None,
    ) -> None:
        widget.set_undeformed(value)
        # not for another opacity, such as a slider's: the box of a large mesh takes a while
        is_other_box = (value is None) != (view.undeformed is None)
        if is_other_box and not isinstance(view.camera, MeshCamera):
            self._fit_side(view, widget, view.camera, fits_undeformed=value is not None)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None
        # with a least height, the whole widget keeps it, not the canvas
        self._rendered_object.fill(_FILLED_MIN_HEIGHT if minimum_height is None else 0)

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
        widget.save_image_button.setText(plain_title(value))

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

    def _clicked(self, hit: MeshHit) -> None:
        view = self._view
        assert view.mesh is not None  # the image is its own
        groups = view.shown_groups
        group = groups[hit.color] if hit.color is not None and len(groups) > 0 else None
        view.clicked.emit(mesh_pick(view.mesh, hit.spot.cell, hit.spot.point, group))

    @staticmethod
    def _refresh_hover_texts(_view: MeshViewLike, widget: QMesh, _value: dict[str, str]) -> None:
        widget.hover_label.rest_again()  # reads them once the pointer has rested

    def _tell(self, hit: MeshHit) -> None:
        """Show the text of the place where the pointer rests."""
        view, widget = self._view, self._rendered_object
        assert view.mesh is not None  # the image is its own
        assert widget is not None
        text = MeshHoverText(
            view.mesh,
            view.shown_field,
            view.shown_component,
            view.magnitude_text,
            view.hover_texts,
        )
        widget.hover_label.show_text(text.at(hit.spot))

    def _put_camera_back(self) -> None:
        view, widget = self._view, self._rendered_object
        assert widget is not None
        self._refresh_camera(view, widget, view.camera)

    def _camera_moved(self) -> None:
        widget = self._rendered_object
        assert widget is not None
        if take_fields(self, self._view, camera=widget.camera()):
            self._view.camera_changed.emit()
