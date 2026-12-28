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
from composeui.core.registry import RendererType, has_renderer, needs_opengl
from composeui.core.renderer import Renderer, ViewLike
from composeui.core.view import DialogView, MeshView, View
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qdrawing import QDrawing
from composeui.qtcore.widgets.qopengl import give_opengl_surface, use_vtk_profile_by_default
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from collections.abc import Iterator

    from composeui.core.colorscale import ColorScale
    from composeui.core.view import Mesh, Shape


def _map_renderer(view: Any) -> Renderer[Any, Any]:
    # Qt Quick and its native libraries are needed only by applications that use maps.
    renderer: Renderer[Any, Any] = import_module("composeui.qtcore.maprenderer").QtMapRenderer(view)
    return renderer


_LOGGER = logging.getLogger("COMPOSEUI")
#: the Qt platforms with OpenGL widgets: not ``offscreen`` nor ``minimal``, among others
_OPENGL_PLATFORMS = frozenset({"xcb", "wayland", "wayland-egl", "windows", "cocoa"})


def _draws_with_vtk() -> bool:
    """Tell whether VTK draws the meshes: it's installed and Qt's platform has OpenGL widgets."""
    return (
        find_spec("vtkmodules") is not None and QGuiApplication.platformName() in _OPENGL_PLATFORMS
    )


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


def _needs_opengl(view: View) -> bool:
    """Tell whether OpenGL draws `view` itself; this loads its own renderer, or its package's."""
    is_drawn_by_vtk = isinstance(view, MeshView) and _draws_with_vtk()
    key = view._renderer_key  # noqa: SLF001 (the views' own rule)
    if key is None or "." not in key:  # a view of ComposeUI
        return is_drawn_by_vtk
    try:
        # first: it loads the package, also for a mesh view that the package extends
        return needs_opengl(RendererType.QT, key) or is_drawn_by_vtk
    except Exception:  # noqa: BLE001 (the renderer's error: the view raises it when it renders)
        _LOGGER.debug("The renderer of the key %r fails to load", key, exc_info=True)
        return False


def _with_views_under(view: View) -> Iterator[View]:
    yield view
    for child in view.children_views:
        yield from _with_views_under(child)


def load_renderers(main_view: View) -> dict[str, Exception]:
    """Load the renderers of the views of `main_view`; get the error of each that fails, by key."""
    views = _with_views_under(main_view)
    keys = {key for view in views for key in view._renderer_keys()}  # noqa: SLF001 (their own rule)
    errors = {key: _load_error(key) for key in keys}
    return {key: error for key, error in errors.items() if error is not None}


def _load_error(key: str) -> Exception | None:
    try:
        has_renderer(RendererType.QT, key)
    except Exception as error:  # noqa: BLE001 (the renderer's error: the caller's to raise)
        return error
    return None


def prepare_opengl(main_view: View) -> None:
    """Load the packages that draw views of `main_view`, and set the OpenGL format if one needs it.

    Before the first widget. A package can choose how Qt uses OpenGL as it's imported, and Qt
    reads this choice only once: a mesh shown first would settle it for a view on a later page.
    An OpenGL widget takes the default format as it's made, and must have its window's.
    """
    # a list: `any` alone would stop at the first, and leave the next packages out
    need_opengl = [_needs_opengl(view) for view in _with_views_under(main_view)]
    if any(need_opengl) and QGuiApplication.platformName() in _OPENGL_PLATFORMS:
        use_vtk_profile_by_default()  # pragma: no cover (a display: `make mesh-test`)


def _draws_with_opengl(view: View) -> bool:
    """Tell whether OpenGL draws `view` or a view under it, not in a dialog: its own window."""
    return _needs_opengl(view) or any(
        _draws_with_opengl(child)
        for child in view.children_views
        if not isinstance(child, DialogView)
    )


def prepare_opengl_surface(view: View, window: QWidget) -> None:
    """Give `window` its OpenGL surface before it shows, if OpenGL will draw a view in it.

    A page is built when it first shows: an OpenGL widget on it would make the window's surface
    OpenGL then, and Qt would make the shown window again, elsewhere.
    """
    if _draws_with_opengl(view) and QGuiApplication.platformName() in _OPENGL_PLATFORMS:
        give_opengl_surface(window)  # pragma: no cover (a display: `make mesh-test`)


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
