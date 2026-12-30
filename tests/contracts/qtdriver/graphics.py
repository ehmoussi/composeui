"""The maps and meshes, on Qt."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QPoint, Qt

from composeui.qtcore._renderers.graphics import QMeshDescription
from composeui.qtcore.widgets.qmap import QMap
from tests.contracts.qtdriver.base import QtBase, _widget

if TYPE_CHECKING:
    from composeui.core.view import MapPoint, MapView, View


class QtGraphics(QtBase):
    async def click_map(self, view: MapView, place: MapPoint) -> None:
        widget = _widget(view)
        assert isinstance(widget, QMap)
        size = 256 * 2 ** float(widget.root.property("zoom"))  # the world's, in pixels
        x, y = _on_world(place.latitude, place.longitude)
        center_x, center_y = _on_world(
            widget.root.property("latitude"), widget.root.property("longitude")
        )
        offset = QPoint(round((x - center_x) * size), round((y - center_y) * size))
        self._qtbot.mouseClick(
            widget.map, Qt.MouseButton.LeftButton, pos=widget.map.rect().center() + offset
        )

    def mesh_description(self, view: View) -> str:
        widget = _widget(view)
        if not isinstance(widget, QMeshDescription):
            pytest.skip("VTK draws the mesh here: see tests/qtcore/test_meshrenderer.py")  # ty: ignore[too-many-positional-arguments]
        return widget.description.text() if widget.description.isVisible() else ""


def _on_world(latitude: float, longitude: float) -> tuple[float, float]:
    """Get a place on the map of the world, from 0 to 1 each way (Web Mercator)."""
    y = math.asinh(math.tan(math.radians(latitude)))
    return (longitude + 180) / 360, (1 - y / math.pi) / 2
