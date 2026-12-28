"""The OpenGL profile that VTK draws with, and a window's OpenGL surface, without loading VTK."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtGui import QSurfaceFormat

if TYPE_CHECKING:
    from qtpy.QtWidgets import QWidget


def with_vtk_profile(surface_format: QSurfaceFormat) -> QSurfaceFormat:  # pragma: no cover (VTK)
    """Get `surface_format` with desktop OpenGL 3.2, core profile: what VTK's shaders need.

    Desktop OpenGL also of Wayland's EGL, which may give OpenGL ES otherwise.
    """
    surface_format.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    surface_format.setVersion(3, 2)
    surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    return surface_format


def use_vtk_profile_by_default() -> None:  # pragma: no cover (VTK: `make mesh-test`)
    """Give the window's own OpenGL context VTK's profile, before it holds a canvas.

    Qt draws a window's OpenGL widgets with a context of the default format, which shares the
    canvas's objects. macOS shares only between contexts of one profile: with its default
    OpenGL 2.1, the window can't show the canvas. Qt reads the default when a window gets its
    first OpenGL widget, so a window shown before a mesh takes it too.
    """
    default = QSurfaceFormat.defaultFormat()
    QSurfaceFormat.setDefaultFormat(with_vtk_profile(default))


def give_opengl_surface(window: QWidget) -> None:  # pragma: no cover (VTK: `make mesh-test`)
    """Give `window` the OpenGL surface that its OpenGL widgets need, before the window shows.

    Qt 6 makes a shown window's native window again when it gets its first OpenGL widget: the
    window vanishes and comes back where the window manager places it. A hidden empty OpenGL
    widget makes the surface OpenGL from the start, without VTK.
    """
    # Qt's OpenGL modules are needed only by applications that draw with OpenGL
    from qtpy.QtOpenGLWidgets import QOpenGLWidget  # noqa: PLC0415 (loaded when used)

    # also for a window that has an OpenGL widget: a mesh can come later, on another page
    use_vtk_profile_by_default()
    if window.findChild(QOpenGLWidget) is not None:  # on the first page, or before a reload
        return
    QOpenGLWidget(window).hide()
