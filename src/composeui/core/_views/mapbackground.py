"""What a map draws under its areas and its points."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Final, Optional, Union

import attrs

#: the zoom, the column and the row of a tile, which its address holds once each
_PLACES: Final = ("{z}", "{x}", "{y}")
#: its site, which `PageNeeds` takes, then its path
_ADDRESS = re.compile(r"(?P<site>https?://[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)*(:[0-9]{1,5})?)/[^\s{}]*")
_PAGE = re.compile(r"https?://\S+")


def _check_address(_server: Any, _attribute: attrs.Attribute[Any], address: str) -> None:
    rest = address
    for place in _PLACES:
        rest = rest.replace(place, "", 1)
    has_places = len(rest) == len(address) - len("".join(_PLACES))
    # the site holds no place: the app agrees to it as it is
    if not has_places or not _ADDRESS.match(address) or not _ADDRESS.fullmatch(rest):
        msg = (
            f"{address!r} isn't the address of tiles: write it with {{z}}, {{x}} and {{y}}, such"
            " as 'https://tiles.example.org/{z}/{x}/{y}.png'."
        )
        raise ValueError(msg)


@attrs.frozen
class TileServer:
    """A server of raster tiles, which a map draws its streets from.

    Use it for a company's own server, or for another style than OpenStreetMap's. The server gives
    images of 256 x 256 pixels, cut as the tiles of OpenStreetMap are, for the zooms 0 to 19.

    On the web, the browser asks the server itself: the app agrees to its `site` in
    `WebSettings.page_needs`, and the server allows other sites to read its tiles (CORS). Where a
    tile is missing, the map shows the countries, as `CountryOutlines` does.
    """

    #: the address of a tile, with ``{z}`` for its zoom, ``{x}`` for its column and ``{y}`` for its
    #: row, e.g. ``"https://tiles.example.org/{z}/{x}/{y}.png"``. The user of a web app can read it,
    #: also a key in it
    address: str = attrs.field(validator=_check_address)
    #: whose tiles they are, e.g. "© Example", which the map shows as plain text
    attribution: str = attrs.field(kw_only=True)
    #: the page that the attribution opens on the web; None: no link
    attribution_url: Optional[str] = attrs.field(
        default=None,
        kw_only=True,
        validator=attrs.validators.optional(attrs.validators.matches_re(_PAGE)),
    )

    @property
    def site(self) -> str:
        """The start of the address, which `PageNeeds.data_from` takes, without the path."""
        match = _ADDRESS.match(self.address)
        assert match is not None
        return match["site"].lower()


@attrs.frozen
class CountryOutlines:
    """The land and the borders of the countries, which a map draws without any network request.

    ComposeUI ships them, simplified for a map of the world or of a continent: closer, the borders
    show as straight lines, and small countries such as Malta or Singapore are missing.
    """


#: what a map draws under its areas and its points
MapBackground = Union[TileServer, CountryOutlines]

#: beside the page's scripts, as the web serves it. Made by scripts/countries.py
_COUNTRIES = Path(__file__).parents[2] / "webcore" / "static" / "countries.json"


def country_polygons() -> list[list[list[tuple[float, float]]]]:
    """Read the land that `CountryOutlines` draws, as the coordinates of a ``MultiPolygon``."""
    polygons: list[list[list[tuple[float, float]]]] = json.loads(
        _COUNTRIES.read_text(encoding="utf-8")
    )["coordinates"]
    return polygons


#: the public server of OpenStreetMap, whose tile usage policy the app follows
OPEN_STREET_MAP: Final = TileServer(
    "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution="© OpenStreetMap contributors",
    attribution_url="https://www.openstreetmap.org/copyright",
)
