"""The maps and meshes, on the web: their scripts draw them, and post the user's clicks."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element

if TYPE_CHECKING:
    from composeui.core.view import MapPoint, MapView, View


class WebGraphics(WebBase):
    async def click_map(self, view: MapView, place: MapPoint) -> None:
        (spec,) = [
            json.loads(part.attributes["data-map"] or "")
            for part in self._tree(view).walk()
            if "data-map" in part.attributes
        ]
        if not spec["enabled"]:  # the page's script sends nothing then
            return
        form = {
            "event": "click",
            "latitude": str(place.latitude),
            "longitude": str(place.longitude),
        }
        points = _element(self._page(), f"{_view_id(view)}-places").attributes["data-content"]
        places = json.loads(points or "")
        if [place.longitude, place.latitude] in places:
            index = places.index([place.longitude, place.latitude])
            form |= {
                "point": str(index),
                "point_latitude": str(place.latitude),
                "point_longitude": str(place.longitude),
            }
        self._send(view, form)

    def mesh_description(self, view: View) -> str:
        drawings = [part for part in self._tree(view).walk() if "data-mesh" in part.attributes]
        (drawing,) = drawings
        described_by = drawing.attributes["aria-describedby"] or ""
        return _element(self._page(), described_by).text
