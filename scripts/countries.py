"""Write the land of the countries that `CountryOutlines` draws under a map.

``uv run python scripts/countries.py`` downloads the countries of Natural Earth
(https://www.naturalearthdata.com/) at 1:110,000,000 and writes their polygons, as a GeoJSON
``MultiPolygon``, to ``src/composeui/webcore/static/countries.json``. It refuses another file than
the one it knows, by its SHA-256. The coordinates keep 2
decimals, about 1 km. Natural Earth is in the public domain.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.request import urlopen

SOURCE = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/"
    "ne_110m_admin_0_countries.geojson"
)
SOURCE_SHA256 = "6866c877d39cba9c357620878839b336d569f8c662d3cfab4cb1dbe2d39c977f"
TARGET = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "composeui"
    / "webcore"
    / "static"
    / "countries.json"
)
LATITUDE_LIMIT = 85.05  # where a Web Mercator map ends
RING_POINTS = 3  # the last point is the first one again


def rounded(ring: list[list[float]]) -> list[list[float]]:
    """Get a ring with 2 decimals, without the points that then fall on the one before."""
    points: list[list[float]] = []
    for longitude, latitude in ring:
        point = [round(longitude, 2), max(-LATITUDE_LIMIT, round(latitude, 2))]
        if not points or point != points[-1]:
            points.append(point)
    return points


def polygons_of(geometry: dict[str, Any]) -> list[list[list[list[float]]]]:
    """Get the polygons of a country, without the islands too small for 2 decimals."""
    coordinates = geometry["coordinates"]
    polygons = [coordinates] if geometry["type"] == "Polygon" else coordinates
    rounded_ones = [[rounded(ring) for ring in polygon] for polygon in polygons]
    return [polygon for polygon in rounded_ones if len(polygon[0]) > RING_POINTS]


def main() -> None:
    with urlopen(SOURCE, timeout=60) as response:  # noqa: S310 (fixed HTTPS URL)
        content = response.read()
    if hashlib.sha256(content).hexdigest() != SOURCE_SHA256:
        message = f"{SOURCE} isn't the file of SOURCE_SHA256"
        raise ValueError(message)
    features = json.loads(content)["features"]
    polygons = [polygon for feature in features for polygon in polygons_of(feature["geometry"])]
    land = {"type": "MultiPolygon", "coordinates": polygons}
    TARGET.write_text(json.dumps(land, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
