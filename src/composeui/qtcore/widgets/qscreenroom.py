from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QSize
from qtpy.QtWidgets import QStyle

if TYPE_CHECKING:
    from qtpy.QtGui import QScreen
    from qtpy.QtWidgets import QWidget


def size_on_screen(window: QWidget, size: tuple[int, int], screen: QScreen) -> QSize:
    """Get `size`, or the room of `screen` below the title bar of `window`, if smaller."""
    style = window.style()
    room = screen.availableGeometry().size()
    title_bar = style.pixelMetric(QStyle.PixelMetric.PM_TitleBarHeight, None, window)
    return QSize(*size).boundedTo(QSize(room.width(), room.height() - title_bar))
