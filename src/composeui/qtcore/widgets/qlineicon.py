"""The icons drawn with lines, as the web's: a chart's toolbar, a password's button."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtGui import QIcon, QPixmap

if TYPE_CHECKING:
    from qtpy.QtGui import QColor


def line_icon(drawing: str, color: QColor, size: int, ratio: float) -> QIcon:
    """Draw an icon of `_toolicons` in `color`, for a screen of `ratio` pixels per point."""
    side = round(size * ratio)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}" height="{side}"'
        f' viewBox="0 0 24 24" fill="none" stroke="{color.name()}" stroke-width="2"'
        f' stroke-linecap="round" stroke-linejoin="round">{drawing}</svg>'
    )
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode())
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)
