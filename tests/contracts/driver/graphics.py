"""The maps and meshes: what a driver does, as the user does.

`ChartsDriver` reads their title and their legend.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from composeui.core.view import MapPoint, MapView, View


#: the keys of the views that these actions work
VIEWS = frozenset({"map", "mesh"})


class GraphicsDriver(Protocol):
    async def click_map(self, view: MapView, place: MapPoint) -> None:
        """Click `view`, a map, maybe a disabled one, at a place, or on its point there if any."""
        ...

    def mesh_description(self, view: View) -> str:
        """Read the text that says what `view`, a mesh, shows, to who can't see it."""
        ...
