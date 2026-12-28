"""The areas of a map read from GeoJSON, such as towns or plots of land."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Union

from composeui.core._json import read_json
from composeui.core._views.mapareas import MapArea, MapKey

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["areas_of"]


def areas_of(
    source: Union[str, Path, Mapping[str, Any]],
    *,
    key: Optional[str] = None,
    text: Optional[str] = None,
    values: Optional[Mapping[Any, Optional[float]]] = None,
) -> list[MapArea]:
    """Get a map's areas from GeoJSON: the path of a file, or its content already read.

    Each feature with a polygon is an area. The others, such as points and lines, are left out.
    `key` is the property that names each area in `MapView.selected_keys` and in `values`. Without
    it, the feature's ``id`` does. `text` is the property shown on hover. `values` gives the value
    of each area by its key, and an area without one takes no color of the scale. Values without
    any area of their keys raise a `ValueError`: the keys are of another property, or numbers in
    one and texts in the other.
    """
    if isinstance(source, Mapping):
        content: Any = source
    else:
        try:
            # some programs write the file with a byte order mark
            content = read_json(Path(source).read_text(encoding="utf-8-sig"))
        except ValueError as error:
            msg = f"Cannot read areas from {source}: {error}"
            raise ValueError(msg) from error
    features = _features(content)
    areas: list[MapArea] = []
    known: set[str] = set()
    for number, feature in enumerate(features, start=1):
        try:
            polygons = list(_polygons(feature.get("geometry")))
            if not polygons:
                continue
            properties = feature.get("properties") or {}
            known.update(properties)
            name = _key_of(feature.get("id") if key is None else properties.get(key))
            shown = None if text is None else properties.get(text)
            areas.append(
                MapArea(
                    polygons=polygons,
                    value=None if values is None or name is None else values.get(name),
                    text="" if shown is None else str(shown),
                    key=name,
                )
            )
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            msg = f"Cannot read an area from the feature {number}: {error}"
            raise ValueError(msg) from error
    for asked in (key, text):
        if areas and asked is not None and asked not in known:
            msg = f"No area has the property {asked!r}: their properties are {sorted(known)}."
            raise ValueError(msg)
    if values and areas and not any(area.key in values for area in areas if area.key is not None):
        msg = (
            f"Cannot color the areas: none of their keys, such as {areas[0].key!r}, is in the"
            f" values, whose keys are such as {next(iter(values))!r}."
        )
        raise ValueError(msg)
    return areas


def _features(content: Any) -> list[Any]:
    kind = content.get("type") if isinstance(content, Mapping) else None
    if kind == "Feature":
        return [content]
    features = content.get("features") if kind == "FeatureCollection" else None
    if not isinstance(features, list):
        msg = "Cannot read areas: give a GeoJSON FeatureCollection with its features, or a Feature."
        raise ValueError(msg)  # noqa: TRY004 (the content of a file, not the caller's type)
    return features


def _polygons(geometry: Optional[Mapping[str, Any]]) -> Iterator[Any]:
    """Get the coordinates of each polygon of a geometry, which can be missing."""
    # a collection can hold others: a list to read rather than calls, however deep it is
    left = [] if geometry is None else [geometry]
    while left:
        shape = left.pop(0)
        if shape["type"] == "Polygon":
            polygons = [shape["coordinates"]]
        elif shape["type"] == "MultiPolygon":
            polygons = shape["coordinates"]
        else:
            polygons = []
            left += shape.get("geometries", [])
        yield from (polygon for polygon in polygons if polygon)


def _key_of(value: Any) -> Optional[MapKey]:
    """Get a key: some programs write whole numbers as 75101.0."""
    return int(value) if isinstance(value, float) and value.is_integer() else value
