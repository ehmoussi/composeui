"""The Qt drawing renderer, and the factories of the lazy map and mesh renderers."""

from __future__ import annotations

import logging
from importlib import import_module
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any

from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import QLabel, QVBoxLayout, QWidget
from typing_extensions import Protocol, override

from composeui.core.renderer import Renderer, ViewLike
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.widgets.qdrawing import QDrawing
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from composeui.core.view import Shape


def _map_renderer(view: Any) -> Renderer[Any, Any]:
    # Qt Quick and its native libraries are needed only by applications that use maps.
    renderer: Renderer[Any, Any] = import_module("composeui.qtcore.maprenderer").QtMapRenderer(view)
    return renderer


_LOGGER = logging.getLogger("COMPOSEUI")
#: the Qt platforms with an OpenGL widget for VTK: not ``offscreen`` nor ``minimal``, among others
_VTK_PLATFORMS = frozenset({"xcb", "wayland", "wayland-egl", "windows", "cocoa"})


def _mesh_renderer(view: Any) -> Renderer[Any, Any]:
    platform = QGuiApplication.platformName()
    has_vtk = find_spec("vtkmodules") is not None
    if has_vtk and platform in _VTK_PLATFORMS:  # pragma: no cover (a display: `make mesh-test`)
        # VTK and its native libraries are needed only by applications that show meshes.
        renderer: Renderer[Any, Any] = import_module(
            "composeui.qtcore.meshrenderer"
        ).QtMeshRenderer(view)
        return renderer
    reason = (
        f"Qt's {platform} platform has no window for VTK to draw in"
        if has_vtk
        else "the mesh needs VTK, which the mesh extra installs"
    )
    _LOGGER.warning("Qt shows the mesh view's description: %s", reason)
    return QtMeshDescriptionRenderer(view)


class MeshDescriptionLike(ViewLike, Protocol):
    title: str
    description: str


class QMeshDescription(QWidget):
    """A mesh view's title above its description, where VTK can't draw the mesh."""

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title: QLabel = plain_label()
        layout.addWidget(self.title)
        self.description: QLabel = plain_label()
        self.description.setWordWrap(True)
        layout.addWidget(self.description)


class QtMeshDescriptionRenderer(QtWidgetRenderer[MeshDescriptionLike, QMeshDescription]):
    def __init__(self, view: MeshDescriptionLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "description": self._refresh_description,
                **dict.fromkeys(
                    ("mesh", "shown_groups", "other_cells", "edges", "camera", "height"),
                    self._ignore,
                ),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QMeshDescription()
            self.refresh()

    @staticmethod
    def _refresh_title(_view: MeshDescriptionLike, widget: QMeshDescription, value: str) -> None:
        widget.title.setText(value)
        widget.title.setVisible(bool(value))

    @staticmethod
    def _refresh_description(
        _view: MeshDescriptionLike, widget: QMeshDescription, value: str
    ) -> None:
        widget.description.setText(value)

    @staticmethod
    def _ignore(_view: MeshDescriptionLike, _widget: QMeshDescription, _value: object) -> None:
        """Leave out what only VTK shows."""


class DrawingViewLike(ViewLike, Protocol):
    shapes: list[Shape]
    bounds: tuple[float, float, float, float] | None
    description: str
    height: int | None


class QtDrawingRenderer(QtWidgetRenderer[DrawingViewLike, QDrawing]):
    def __init__(self, view: DrawingViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "shapes": self._refresh_shapes,
                "bounds": self._refresh_bounds,
                "description": self._refresh_description,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QDrawing()
            self.refresh()

    @staticmethod
    def _refresh_shapes(
        _view: DrawingViewLike, rendered_object: QDrawing, value: list[Shape]
    ) -> None:
        rendered_object.shapes = value
        rendered_object.set_drawing()

    @staticmethod
    def _refresh_bounds(
        _view: DrawingViewLike,
        rendered_object: QDrawing,
        value: tuple[float, float, float, float] | None,
    ) -> None:
        rendered_object.bounds = value
        rendered_object.set_drawing()

    @staticmethod
    def _refresh_description(_view: DrawingViewLike, rendered_object: QDrawing, value: str) -> None:
        rendered_object.description = value
        rendered_object.set_drawing()

    @staticmethod
    def _refresh_height(
        _view: DrawingViewLike, rendered_object: QDrawing, value: int | None
    ) -> None:
        rendered_object.setMinimumHeight(0 if value is None else value)
        rendered_object.setMaximumHeight(_QWIDGETSIZE_MAX if value is None else value)
        rendered_object.updateGeometry()
