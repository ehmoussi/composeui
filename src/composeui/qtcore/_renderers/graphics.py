"""The Qt drawing renderer, and the factories of the lazy map and mesh renderers."""

from __future__ import annotations

import functools
import logging
from importlib import import_module
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, NamedTuple

from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import QLabel, QVBoxLayout, QWidget
from typing_extensions import Protocol, override

from composeui.core._views.meshes import FieldColoring, FieldColorings
from composeui.core.renderer import Renderer, ViewLike
from composeui.core.view import DialogView, MeshView, View
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qdrawing import QDrawing
from composeui.qtcore.widgets.qopengl import give_opengl_surface
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from composeui.core.colorscale import ColorScale
    from composeui.core.view import Mesh, Shape


def _map_renderer(view: Any) -> Renderer[Any, Any]:
    # Qt Quick and its native libraries are needed only by applications that use maps.
    renderer: Renderer[Any, Any] = import_module("composeui.qtcore.maprenderer").QtMapRenderer(view)
    return renderer


_LOGGER = logging.getLogger("COMPOSEUI")
#: the Qt platforms with an OpenGL widget for VTK: not ``offscreen`` nor ``minimal``, among others
_VTK_PLATFORMS = frozenset({"xcb", "wayland", "wayland-egl", "windows", "cocoa"})


def _draws_with_vtk() -> bool:
    """Tell whether VTK draws the meshes: it's installed and Qt's platform has OpenGL widgets."""
    return find_spec("vtkmodules") is not None and QGuiApplication.platformName() in _VTK_PLATFORMS


def _mesh_renderer(view: Any) -> Renderer[Any, Any]:
    platform = QGuiApplication.platformName()
    has_vtk = find_spec("vtkmodules") is not None
    if _draws_with_vtk():  # pragma: no cover (a display: `make mesh-test`)
        # VTK and its native libraries are needed only by applications that show meshes.
        renderer: Renderer[Any, Any] = import_module(
            "composeui.qtcore.meshrenderer"
        ).QtMeshRenderer(view)
        return renderer
    reason = (
        f"Qt's {platform} platform has no window for VTK to draw in"
        if has_vtk
        else "the mesh needs VTK, which the vtk extra installs"
    )
    _LOGGER.warning("Qt shows the mesh view's description: %s", reason)
    return QtMeshDescriptionRenderer(view)


def _holds_mesh(view: View) -> bool:
    """Tell whether `view` or a view under it is a mesh view, not in a dialog: its own window."""
    if isinstance(view, MeshView):
        return True
    return any(
        _holds_mesh(child) for child in view.children_views if not isinstance(child, DialogView)
    )


def give_mesh_surface(view: View, window: QWidget) -> None:
    """Give `window` its OpenGL surface before it shows, if VTK will draw a mesh of `view` in it.

    A page is built when it first shows: a mesh on it would make the window's surface OpenGL
    then, and Qt would make the shown window again, elsewhere.
    """
    if _holds_mesh(view) and _draws_with_vtk():  # pragma: no cover (a display: `make mesh-test`)
        give_opengl_surface(window)


#: a mesh view's fields that its colors and its legend are made of
MESH_COLORING_FIELDS = (
    "mesh",
    "shown_field",
    "shown_component",
    "field_range",
    "color_scale",
    "magnitude_text",
)


class MeshColoringLike(ViewLike, Protocol):
    mesh: Mesh | None
    shown_field: str | None
    shown_component: int | None
    field_range: tuple[float, float] | None
    color_scale: ColorScale
    magnitude_text: str
    value_format: str


class ShownColoring(NamedTuple):
    """The mesh that a mesh view shows, how its field colors it, and the scale of the colors."""

    mesh: Mesh | None
    coloring: FieldColoring | None
    scale: ColorScale


class MeshColorings:
    """The field coloring of a mesh view, kept at its inputs: a large mesh's takes a while."""

    def __init__(self) -> None:
        self._colorings = FieldColorings()

    def coloring(self, view: MeshColoringLike, name: str, value: object) -> ShownColoring:
        """Get the view's coloring, with `value` for its field `name`, or the view's own.

        A renderer refreshes a field before the view holds its value.
        """
        inputs: tuple[Any, ...] = tuple(
            value if field == name else getattr(view, field) for field in MESH_COLORING_FIELDS
        )
        return ShownColoring(inputs[0], self._colorings.coloring(*inputs), inputs[4])


def show_field_legend(legend: QColorLegend, shown: ShownColoring, value_format: str) -> None:
    """Show the legend of a mesh view's field, its values in `value_format`, or hide it."""
    coloring = shown.coloring
    legend.setVisible(coloring is not None and coloring.title != "")
    if coloring is not None:
        legend.set_title(coloring.title)
        legend.show_scale(shown.scale, coloring.low, coloring.high, value_format)


class MeshDescriptionLike(MeshColoringLike, Protocol):
    title: str
    description: str


class QMeshDescription(QWidget):
    """A mesh view's title above its description, where VTK can't draw the mesh.

    The legend of its field shows under the description.
    """

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title: QLabel = plain_label()
        layout.addWidget(self.title)
        self.description: QLabel = plain_label()
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.legend = QColorLegend()
        self.legend.setVisible(False)
        layout.addWidget(self.legend)


class QtMeshDescriptionRenderer(QtWidgetRenderer[MeshDescriptionLike, QMeshDescription]):
    def __init__(self, view: MeshDescriptionLike) -> None:
        super().__init__(view)
        self._colorings = MeshColorings()
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
                "description": self._refresh_description,
                "value_format": self._refresh_value_format,
                **dict.fromkeys(
                    (
                        "shown_groups",
                        "other_cells",
                        "edges",
                        "edge_width",
                        "edge_color",
                        "orientation_axes",
                        "camera",
                        "height",
                        "save_image_text",
                        "deformation",
                        "deformation_scale",
                    ),
                    self._ignore,
                ),
                **{
                    name: functools.partial(self._refresh_legend, name)
                    for name in MESH_COLORING_FIELDS
                },
            }
        )

    def _refresh_legend(
        self, name: str, view: MeshDescriptionLike, widget: QMeshDescription, value: object
    ) -> None:
        shown = self._colorings.coloring(view, name, value)
        show_field_legend(widget.legend, shown, view.value_format)

    def _refresh_value_format(
        self, view: MeshDescriptionLike, widget: QMeshDescription, value: str
    ) -> None:
        shown = self._colorings.coloring(view, "value_format", value)
        show_field_legend(widget.legend, shown, value)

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

    @override
    @staticmethod
    def _refresh_tooltip(_view: DrawingViewLike, rendered_object: QDrawing, value: str) -> None:
        rendered_object.tooltip = value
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
