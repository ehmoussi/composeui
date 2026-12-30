"""The maps and meshes: a terminal shows none, so that their shared tests skip here."""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn

from tests.contracts.textualdriver.base import TextualBase

if TYPE_CHECKING:
    from composeui.core.view import MapPoint, MapView, View


class TextualGraphics(TextualBase):
    async def click_map(self, view: MapView, place: MapPoint) -> None:
        del place
        _not_shown(view)

    def mesh_description(self, view: View) -> str:
        _not_shown(view)


def _not_shown(view: View) -> NoReturn:
    msg = f"A terminal shows no {type(view).__name__}: call `skip_unless_shown` first."
    raise AssertionError(msg)
