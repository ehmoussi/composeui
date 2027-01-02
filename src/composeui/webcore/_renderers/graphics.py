"""The web renderers of maps, meshes and drawings, which the page's scripts and SVG draw."""

from __future__ import annotations

import functools
import hashlib
import json
import math
import threading
from array import array
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Final,
    Literal,
    NamedTuple,
    Optional,
    get_args,
)

from markupsafe import Markup
from typing_extensions import Protocol, assert_never, override

from composeui.core._userchanges import take_viewport
from composeui.core._views.graphics import (
    MAP_POINT_RADIUS,
    area_marks,
    map_marks,
    selected_indexes,
)
from composeui.core._views.mapareas import MapHexagon, outlines_differ
from composeui.core._views.meshes import (
    MESH_AMBIENT,
    MESH_AXIS_COLORS,
    MESH_LIGHT_POSITION,
    MESH_LINE_WIDTH,
    MESH_OTHER_GREY,
    MESH_OTHER_OPACITY,
    MESH_VIEW_ANGLE,
    FieldColoring,
    FieldColorings,
    MeshDisplacements,
    MeshFit,
    MeshHoverText,
    MeshMove,
    MeshSpot,
    cells_outside,
    corner_numbers,
    first_values,
    has_point,
    mesh_fit,
    mesh_pick,
    mesh_surfaces,
    mesh_table,
    position_inputs,
)
from composeui.core.backend import series_color, take_fields
from composeui.core.renderer import ViewLike
from composeui.core.view import (
    OPEN_STREET_MAP,
    ArrowShape,
    CameraPreset,
    CameraSide,
    CircleShape,
    ColorLegendView,
    DimensionShape,
    DrawingView,
    FieldLocation,
    FillPattern,
    LineShape,
    LineStyle,
    LineWeight,
    MapPoint,
    MapView,
    Mesh,
    MeshCamera,
    MeshPick,
    OtherCells,
    PolygonShape,
    TextAnchor,
    TextShape,
    TileServer,
    UndeformedEdges,
    UndeformedSurface,
)
from composeui.core.webwidget import PageNeeds
from composeui.webcore._renderers.charts import color_legend_html
from composeui.webcore._renderers.content import _ROLE_MARKUP
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import is_agreed, log_refused
from composeui.webcore.webrenderer import (
    _WHOLE,
    OutdatedDataError,
    UnknownPlaceError,
    UnsupportedEventError,
    WebRenderer,
    is_index,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from numpy.typing import NDArray

    from composeui.core.backend import SignalNoArgs
    from composeui.core.colorscale import ColorScale
    from composeui.core.signal import Signal
    from composeui.core.view import MapArea, MapBackground, MapKey, SelectionMode, Shape


class MapViewLike(ViewLike, Protocol):
    title: str
    center: MapPoint | None
    zoom: float | None
    world_longitude: float | None
    points: list[MapPoint]
    color_scale: ColorScale
    legend_title: str
    value_format: str
    areas: list[MapArea]
    area_color_scale: ColorScale
    area_legend_title: str
    area_value_format: str
    area_opacity: float
    selection_mode: SelectionMode | None
    selected_keys: Sequence[MapKey]
    point_opacity: float
    height: int
    background: MapBackground | None
    user_agent: str
    clicked: Signal[float, float]
    viewport_changed: SignalNoArgs

    def click_at(self, latitude: float, longitude: float, point: MapPoint | None) -> None: ...


#: the parts of a map that grow with its points and areas, each in an element of its own: an
#: answer leaves out those that the page has. The outlines of the areas; the points' places; and
#: their marks, which are their colors, radii and texts
_MapPart = Literal["outlines", "places", "marks"]
_MAP_PARTS: Final[frozenset[_MapPart]] = frozenset(get_args(_MapPart))


def _compact_json(content: object) -> str:
    return json.dumps(content, allow_nan=False, separators=(",", ":"))


def _attribution_html(server: TileServer) -> Markup:
    if server.attribution_url is None:
        return Html("{}").format(server.attribution)
    return Html('<a href="{}" rel="noreferrer">{}</a>').format(
        server.attribution_url, server.attribution
    )


class WebMapRenderer(WebRenderer[MapViewLike]):
    """A map that the page's script draws with deck.gl, from the JSON in its `data-map`.

    The page keeps its map across the swaps, and the viewport that the user moved it to, ahead of
    the server: it posts each move once the gesture ends. The viewport's number counts the changes
    of the center and the zoom that the app made. The page sends its number back: a move made
    before the page showed the app's last viewport is dropped, as the app's comes after it.

    The indexes of the selected points and areas go in an element of their own, swapped alone
    when only they change: the script then marks them on the map shown, which keeps its tiles.

    The parts that grow with the points and the areas (`_MapPart`) go in elements of their own too,
    sent with the page, then only when they change: `page.js` moves the element shown into a new map
    that comes without it. Its number says which part the rest of the map goes with. A page that has
    an older one asks for the right ones (the "parts" event).
    """

    _role = "map"
    is_labelable = False
    _part_marks = ("_is_whole", "_new_parts")

    @property
    @override
    def takes_events(self) -> bool:
        # a disabled map still asks for its parts: `dispatch` refuses the user's events
        return (
            self._is_view_shown
            and self._is_held
            and (self.parent is None or self.parent.passes_events(self))
        )

    def __init__(self, view: MapViewLike) -> None:
        super().__init__(view)
        #: the map is to go to the page, not only what is selected; and of its parts the
        #: `_new_parts`
        self._is_whole = True
        self._viewport_number = 0
        #: the parts to go to the page, and the number of each, which counts its changes
        self._new_parts = _MAP_PARTS
        self._numbers: dict[_MapPart, int] = {"outlines": 0, "places": 0, "marks": 0}
        #: the outlines to draw, by area
        self._outlines = [area.polygons for area in view.areas]
        #: what the places and the marks last read were, for a new list of the same ones
        self._digests: dict[_MapPart, bytes] = {}
        #: whether to read the points' places again, and their marks (`_read_points`)
        self._has_new_points = True
        self._has_new_marks = True
        #: the range of the points' legend, and the marks' JSON until it goes to the page
        self._legend_range: tuple[float, float] | None = None
        self._marks_json: str | None = None
        #: what `_fit` read, and what it gave
        self._fit_inputs: tuple[Any, ...] = ()
        self._fitted: tuple[MapPoint, float, float] | None = None
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "title",
                    "world_longitude",
                    "legend_title",
                    "value_format",
                    "point_opacity",
                    "area_color_scale",
                    "area_legend_title",
                    "area_value_format",
                    "area_opacity",
                    "height",
                    "background",
                    "user_agent",
                ),
                self._mark_dirty,
            )
        )
        self._refresh_dispatcher.update(dict.fromkeys(("center", "zoom"), self._refresh_viewport))
        self._refresh_dispatcher["points"] = self._refresh_points
        self._refresh_dispatcher["color_scale"] = self._refresh_color_scale
        self._refresh_dispatcher["areas"] = self._refresh_areas
        # a click reads it
        self._refresh_dispatcher["selection_mode"] = lambda _view, _rendered_object, _value: None
        # not the whole map
        self._refresh_dispatcher["selected_keys"] = super()._mark_dirty

    @override
    def _mark_dirty(self, view: MapViewLike, rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)

    def _refresh_viewport(
        self, view: MapViewLike, rendered_object: str, value: MapPoint | float | None
    ) -> None:
        self._viewport_number += 1
        self._mark_dirty(view, rendered_object, value)

    def _refresh_points(
        self, view: MapViewLike, rendered_object: str, points: list[MapPoint]
    ) -> None:
        self._has_new_points = self._has_new_marks = True
        self._mark_dirty(view, rendered_object, points)

    def _refresh_color_scale(
        self, view: MapViewLike, rendered_object: str, scale: ColorScale
    ) -> None:
        self._has_new_marks = True
        self._mark_dirty(view, rendered_object, scale)

    def _refresh_areas(self, view: MapViewLike, rendered_object: str, areas: list[MapArea]) -> None:
        outlines = [area.polygons for area in areas]
        if outlines_differ(outlines, self._outlines):
            self._outlines = outlines
            self._renew("outlines")
        self._mark_dirty(view, rendered_object, areas)

    @override
    def show_again(self, parts: Mapping[str, Any] = _WHOLE) -> None:
        if len(parts) == 0:
            self._new_parts = _MAP_PARTS
        super().show_again(parts)

    @override
    def changed_parts(self) -> Mapping[str, Any]:
        if self.is_in_page:  # else its next page brings it whole, and only then reads its points
            self._read_points()  # the marks would miss what the points change
        return super().changed_parts()

    def _renew(self, part: _MapPart) -> None:
        self._numbers[part] += 1
        self._new_parts |= {part}

    def _read_points(self) -> None:
        """Find which parts the points and their scale change, once for each change of them.

        An app often gives new points at the same places: their new values change the marks alone.
        """
        if self._has_new_points:
            points = self._view.points
            coordinates = (c for point in points for c in (point.longitude, point.latitude))
            self._compare("places", array("d", coordinates).tobytes())
            self._has_new_points = False
        if self._has_new_marks:
            self._marks_json = self._read_marks()
            self._compare("marks", self._marks_json.encode())
            self._has_new_marks = False

    def _read_marks(self) -> str:
        """Get the JSON of the points' colors, radii and texts, and note their legend."""
        marks = map_marks(self._view.points, self._view.color_scale)
        self._legend_range = marks.legend
        has_one_radius = all(radius == MAP_POINT_RADIUS for radius in marks.radii)
        return _compact_json(
            {
                # None: all the points take the one color of a map without values
                "colors": None if marks.legend is None else marks.colors,
                # None: all the points of the radius of a `MapPoint`
                "radii": None if has_one_radius else marks.radii,
                # None: no point shows a text on hover
                "texts": marks.texts if any(marks.texts) else None,
            }
        )

    def _compare(self, part: _MapPart, content: bytes) -> None:
        """Renew `part` if its content isn't the last one, known by a digest: it can be large."""
        digest = hashlib.blake2b(content, digest_size=16).digest()
        if self._digests.setdefault(part, digest) != digest:
            self._digests[part] = digest
            self._renew(part)

    def _fit(self) -> tuple[MapPoint, float, float]:
        """Get `MapView.point_bounds`, computed once for the same places and outlines."""
        view = self._view
        numbers = self._numbers["places"], self._numbers["outlines"]
        inputs = *numbers, view.center, view.world_longitude
        if self._fitted is None or inputs != self._fit_inputs:
            self._fit_inputs = inputs
            self._fitted = MapView.point_bounds(
                view.points, view.center, view.world_longitude, view.areas
            )
        return self._fitted

    @override
    def kept_state(self) -> object | None:
        # the page keeps the user's viewport of this number, by the widget's id
        viewport = self._viewport_number, self._view.center, self._view.zoom
        return viewport, self._numbers, self._outlines, self._digests

    @override
    def restore_state(self, state: Any) -> None:
        (number, center, zoom), numbers, outlines, digests = state
        # never the number of another part, which another tab can still have: `_read_points`
        # compares the points with the digests
        self._numbers, self._digests = dict(numbers), dict(digests)
        self._numbers["outlines"] += outlines_differ(self._outlines, outlines)
        # one that the app set while the page was freed: the page shows it
        is_same = self._view.center is center and self._view.zoom == zoom
        self._viewport_number = number + (not is_same)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        is_whole, self._is_whole = self._is_whole, False
        if oob and not is_whole:
            return self._selected_html(oob=True)
        view = self._view
        self._read_points()
        parts = self._new_parts if oob else _MAP_PARTS
        self._new_parts = frozenset()
        parts_html = Markup().join(self._part_html(part) for part in sorted(parts))
        self._marks_json = None
        center, span_x, span_y = self._fit()
        areas = area_marks(view.areas, view.area_color_scale)
        server = self._shown_server()
        spec = _compact_json(
            {
                "number": self._viewport_number,
                "latitude": center.latitude,
                "longitude": center.longitude,
                "zoom": view.zoom,
                "span": [span_x, span_y],
                "parts": self._numbers,
                "opacity": view.point_opacity,
                "area_colors": None if areas.legend is None else areas.colors,
                "area_texts": areas.texts if any(areas.texts) else None,
                "area_opacity": view.area_opacity,
                "tiles": None if server is None else server.address,
                # also in the place of tiles that the page can't ask for
                "countries": view.background is not None and server is None,
                "enabled": self.is_enabled,
            }
        )
        return Html(
            '<figure {root} class="flex w-full flex-col gap-2">{caption}'
            # the id: htmx gives the focus back to the element of the same one after a swap
            '<div id="{widget}-map" data-map="{spec}" data-widget="{widget}" data-enlarge-body'
            ' role="region"'
            ' aria-label="{title}" tabindex="0" style="height:{height}px;position:relative;'
            'width:100%;background:#e5e7eb"></div>{parts}{selected}{area_legend}{legend}'
            "<small>{attribution}</small></figure>"
        ).format(
            root=self._root_attributes(oob=oob),
            caption=self._caption_html(),
            title=view.title,
            spec=spec,
            widget=self.widget_id,
            height=view.height,
            parts=parts_html,
            selected=self._selected_html(oob=False),
            area_legend=self._legend(
                view.area_color_scale, view.area_legend_title, view.area_value_format, areas.legend
            ),
            legend=self._legend(
                view.color_scale, view.legend_title, view.value_format, self._legend_range
            ),
            attribution=Markup() if server is None else _attribution_html(server),
        )

    def _shown_server(self) -> TileServer | None:
        """Get the server of the tiles, None too when the app didn't agree that the page asks it."""
        server = self._view.background
        if not isinstance(server, TileServer):
            return None
        if server.site == OPEN_STREET_MAP.site:
            return server
        needs = PageNeeds(data_from=(server.site,))
        if is_agreed(needs, self._agreed_needs):
            return server
        log_refused(
            f"The tiles of {server.site} don't show", server.site, needs, self._agreed_needs
        )
        return None

    def _part_html(self, part: _MapPart) -> Markup:
        """Get the element that holds a part of the map, which the page keeps by its number."""
        return Html(
            '<span id="{}-{}" hidden data-map-part="{}" data-number="{}" data-content="{}"></span>'
        ).format(self.widget_id, part, part, self._numbers[part], self._part_json(part))

    def _part_json(self, part: _MapPart) -> str:
        if part == "outlines":
            return self._outlines_json()
        if part == "places":
            return _compact_json([[p.longitude, p.latitude] for p in self._view.points])
        if part == "marks":
            return self._read_marks() if self._marks_json is None else self._marks_json
        assert_never(part)

    def _outlines_json(self) -> str:
        """Get the outlines of the areas, each as its polygons, or as its number for a hexagon.

        The number is 6 times shorter than the corners, which the script finds from the grid's
        `columns`. A grid other than the first one's, and a hexagon that the date line cuts, go
        as polygons.
        """
        columns = next(
            (outline.columns for outline in self._outlines if isinstance(outline, MapHexagon)), 0
        )
        areas = [
            outline.cell
            if isinstance(outline, MapHexagon) and outline.columns == columns and not outline.is_cut
            else outline.pieces
            for outline in self._outlines
        ]
        return _compact_json({"columns": columns, "areas": areas})

    def _selected_html(self, *, oob: bool) -> Markup:
        """Get the element that holds the indexes of the selected points and areas."""
        view = self._view
        return Html('<span id="{}-selected" hidden data-map-selected="{}"{}></span>').format(
            self.widget_id,
            json.dumps(
                {
                    "points": selected_indexes(view.points, view.selected_keys),
                    "areas": selected_indexes(view.areas, view.selected_keys),
                },
                separators=(",", ":"),
            ),
            Markup(' hx-swap-oob="true"') if oob else Markup(),
        )

    def _clicked_point(self, form: Mapping[str, str]) -> MapPoint | None:
        """Get the point that a click names, None for none, or for one that the map lost.

        The page names it by its index and its place: other points may have come since the page
        drew its own.
        """
        index = form.get("point", "")
        points = self._view.points
        if not is_index(index) or int(index) >= len(points):
            return None
        point = points[int(index)]
        try:
            place = float(form.get("point_latitude", "")), float(form.get("point_longitude", ""))
        except ValueError:
            return None
        return point if place == (point.latitude, point.longitude) else None

    @staticmethod
    def _legend(
        scale: ColorScale, title: str, value_format: str, legend: tuple[float, float] | None
    ) -> Markup:
        """Get the legend of the points' colors, or the areas', or nothing without a value."""
        if legend is None:
            return Markup()
        return Html(
            '<div class="flex w-full flex-col gap-1" style="max-width:32rem" data-map-legend>'
            "{}</div>"
        ).format(color_legend_html(scale, title, *legend, value_format))

    def _caption_html(self) -> Markup:
        """Get the map's title, with the button enlarging it at its end if it has one."""
        enlarge = self._enlarge_html()
        if enlarge == "":
            return Html("<figcaption>{}</figcaption>").format(self._view.title)
        return Html(
            '<div class="flex w-full items-center gap-2">'
            '<figcaption class="min-w-0 flex-1">{}</figcaption>{}</div>'
        ).format(self._view.title, enlarge)

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "parts":
            self._new_parts = _MAP_PARTS
            self._mark_dirty(self._view, self.widget_id, None)
            return
        if event not in ("click", "viewport") or not self.is_enabled:
            super().dispatch(event, form)
        try:
            point = MapPoint(
                latitude=float(form.get("latitude", "")),
                longitude=float(form.get("longitude", "")),
            )
            zoom = float(form.get("zoom", "")) if event == "viewport" else 0.0
        except ValueError:
            raise UnsupportedEventError(self, event) from None
        if not 0 <= zoom <= MapView.MAX_ZOOM:
            super().dispatch(event, form)
        if event == "click":
            clicked = self._clicked_point(form)
            if clicked is None and "point" in form:
                # the user aimed at a point, not at the area under it
                self._view.clicked.emit(point.latitude, point.longitude)
            else:
                self._view.click_at(point.latitude, point.longitude, clicked)
        elif form.get("number") == str(self._viewport_number):
            latitude, longitude = point.latitude, point.longitude
            take_viewport(self, self._view, latitude=latitude, longitude=longitude, zoom=zoom)


class MeshViewLike(ViewLike, Protocol):
    title: str
    mesh: Mesh | None
    description: str
    shown_groups: list[str]
    other_cells: OtherCells
    edges: bool
    edge_width: float
    edge_color: str
    orientation_axes: bool
    camera: MeshCamera | CameraPreset | CameraSide | None
    height: int
    shown_field: str | None
    shown_component: int | None
    field_range: tuple[float, float] | None
    color_scale: ColorScale
    magnitude_text: str
    value_format: str
    deformation: str | None
    deformation_scale: float
    undeformed: UndeformedEdges | UndeformedSurface | None
    save_image_text: str
    hover_texts: dict[str, str]
    camera_changed: SignalNoArgs
    clicked: Signal[MeshPick]


#: raised when `_geometry` makes other surfaces from the same mesh, or writes them another way
_GEOMETRY_FORMAT: Final = 5
#: a mesh this many times farther from the origin than its size is sent around its own middle
_FAR: Final = 16


def _geometry_version(mesh: Mesh, groups: list[str], other_cells: OtherCells) -> str:
    """Get the version of the surfaces that a mesh view shows: what they are made from."""
    # a browser keeps a geometry for a year at its version: another way to make it is another one
    parts = [_GEOMETRY_FORMAT, mesh.digest, *groups, other_cells.value if groups else ""]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


class _Places(NamedTuple):
    """Where a geometry's points and faces come from in the mesh: what a field's values need.

    The numbers are uint32, half the memory of int64: each session keeps its own.
    """

    #: the mesh's points used, in the order of the body's points
    used: NDArray[Any]
    #: each part's cell of each triangle, then of each segment, in the body's order
    cells: list[NDArray[Any]]
    #: the same, the cell whose value comes first (`MeshSurface.triangle_value_cells`)
    value_cells: list[NDArray[Any]]
    #: where each part's triangles and segments are in the body: the offset of the triangles'
    #: points, in bytes, and their count of triangles, then the same of the segments. A field
    #: on the cells' corners reads them back (`_unpacked`), rather than the geometry keep them
    #: twice
    in_body: list[tuple[int, int, int, int]]


class _Geometry(NamedTuple):
    """The surfaces of a mesh view's parts, as the page reads them, and where they come from."""

    #: what the geometry's route answers (see `_geometry`)
    body: bytes
    places: _Places


def _packed(numbers: NDArray[Any]) -> bytes:
    """Write rows of numbers of 4 bytes so that they compress well, without rounding any.

    It writes each row as its difference with the row before, modulo 2**32, a float as the integer
    of the same bits. It goes column after column: the first byte of every difference, then the
    second of every one, up to the fourth. Two rows side by side in a mesh hold near numbers, so
    most of these bytes are 0 or 255, and repeat. For a mesh with regular numbering, the gzip of
    the answer then takes several times less time, and far fewer bytes.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    rows = numbers.view("<u4")
    steps = rows.copy()
    steps[1:] -= rows[:-1]
    body: bytes = (
        np.ascontiguousarray(steps.T).reshape(-1).view(np.uint8).reshape(-1, 4).T.tobytes()
    )
    return body


def _middle(points: NDArray[Any]) -> list[float]:
    """Get the place that a geometry's points are counted from: the origin, unless it is far.

    The page and the graphics card count in 32 bits: in geographic coordinates, such as
    6,860,000 m, they would round each point to half a meter.
    """
    if len(points) == 0:
        return [0.0, 0.0, 0.0]
    low, high = points.min(axis=0), points.max(axis=0)
    middle = (low + high) / 2
    if abs(middle).max() <= _FAR * (high - low).max():
        return [0.0, 0.0, 0.0]
    values: list[float] = middle.tolist()
    return values


def _unpacked(body: bytes, offset: int, count: int, width: int) -> NDArray[Any]:
    """Get back the `count` rows of `width` integers that `_packed` wrote in `body` at `offset`."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    in_bytes = np.frombuffer(body, np.uint8, count * width * 4, offset).reshape(4, -1)
    steps = np.ascontiguousarray(in_bytes.T).reshape(-1).view("<u4").reshape(width, count)
    rows: NDArray[Any] = np.cumsum(steps, axis=1, dtype=np.uint32).T
    return rows


def _geometry(mesh: Mesh, groups: tuple[str, ...], other_cells: OtherCells) -> _Geometry:
    """Get the surfaces of a mesh view's parts, as the page's script reads them.

    A little-endian uint32, the length of a JSON header; the header, padded with spaces to 4 bytes;
    the points used, as float32 x, y, z from the header's `middle`; then each part's triangles,
    edges and segments, as uint32. `_packed` writes each of these arrays. The other cells' part has
    no edges: it never draws them. The header counts them, and each part's quads
    (`MeshSurface.quad_count`). The page doesn't have the cells' numbers: it names a face by its
    place, which `_Places` gives the cell of.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    if len(groups) == 0:
        cells: list[NDArray[Any]] = [np.arange(mesh.cell_count)]
    else:
        cells = [mesh.group_cells([name]) for name in groups]
        if other_cells is not OtherCells.HIDDEN:
            cells.append(cells_outside(mesh, groups))
    # the other cells apart: the groups' faces already come forward of theirs (`meshes.js`)
    group_count = max(1, len(groups))
    surfaces = mesh_surfaces(mesh, cells[:group_count])
    if len(cells) > group_count:
        surfaces += mesh_surfaces(mesh, cells[group_count:])
    has_edges = [len(groups) == 0 or index < len(groups) for index in range(len(cells))]
    edges = [
        surface.edges if shown else surface.edges[:0] for surface, shown in zip(surfaces, has_edges)
    ]
    is_used = np.zeros(len(mesh.points), dtype=bool)
    for indices in (*(s.triangles for s in surfaces), *edges, *(s.segments for s in surfaces)):
        is_used[indices] = True
    used = np.flatnonzero(is_used)
    # each point's number among those used
    numbers = (np.cumsum(is_used, dtype=np.int64) - 1).astype("<u4")

    def numbered(indices: NDArray[Any]) -> bytes:
        return _packed(numbers[indices])

    points = mesh.points[used]
    middle = _middle(points)
    header = json.dumps(
        {
            "points": len(used),
            "middle": middle,
            "parts": [
                [len(s.triangles), len(e), len(s.segments), s.quad_count]
                for s, e in zip(surfaces, edges)
            ],
        },
        separators=(",", ":"),
    ).encode()
    header += b" " * (-len(header) % 4)
    blocks = [
        np.uint32(len(header)).astype("<u4").tobytes(),
        header,
        _packed((points - middle).astype("<f4")),
    ]
    in_body: list[tuple[int, int, int, int]] = []
    offset = sum(map(len, blocks))
    for surface, part_edges in zip(surfaces, edges):
        part = [
            numbered(surface.triangles),
            numbered(part_edges),
            numbered(surface.segments),
        ]
        segments_at = offset + sum(map(len, part[:2]))
        in_body.append((offset, len(surface.triangles), segments_at, len(surface.segments)))
        offset += sum(map(len, part))
        blocks += part

    def joined(triangle_cells: NDArray[Any], segment_cells: NDArray[Any]) -> NDArray[Any]:
        cell_numbers: NDArray[Any] = np.concatenate([triangle_cells, segment_cells])
        return cell_numbers.astype(np.uint32)

    part_cells = [joined(s.triangle_cells, s.segment_cells) for s in surfaces]
    value_cells = [
        numbers
        if s.triangle_value_cells is s.triangle_cells
        else joined(s.triangle_value_cells, s.segment_cells)
        for s, numbers in zip(surfaces, part_cells)
    ]
    places = _Places(used.astype(np.uint32), part_cells, value_cells, in_body)
    return _Geometry(b"".join(blocks), places)


def _field_version(
    geometry_version: str, mesh: Mesh, view: MeshViewLike, coloring: FieldColoring
) -> str:
    """Get the version of a mesh view's field: what its positions on the scale are made from."""
    # the digest of the field shown only: a mesh may hold many large fields
    field = None if view.shown_field is None else mesh.fields.get(view.shown_field)
    parts = [
        geometry_version,
        None if field is None else field.digest,
        view.shown_field,
        view.shown_component,
        coloring.low,
        coloring.high,
        repr(position_inputs(view.color_scale)),
    ]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


class _Source(NamedTuple):
    """What the surfaces of a mesh view are made from, their version, and what reads them."""

    version: str
    mesh: Mesh
    groups: tuple[str, ...]
    other_cells: OtherCells
    #: whether the view shows a field on the cells' corners, which reads the body at each step
    has_corner_field: bool

    def geometry(self) -> _Geometry:
        return _geometry(self.mesh, self.groups, self.other_cells)


def _make_field(results: _MeshResults, source: _Source, coloring: FieldColoring) -> bytes:
    """Get a field's positions on the scale, as the page's script reads them.

    Little-endian float32, NaN where there is no value: one per point of the geometry; or, of
    each part in turn, one per triangle, then per segment; or one per corner of each triangle,
    then of each segment, which the script draws with points of their own.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    positions = coloring.positions
    values: NDArray[Any]
    if coloring.on is FieldLocation.POINTS:
        values = positions[results.places(source, "field").used]
    elif coloring.on is FieldLocation.CELLS:
        places = results.places(source, "field")
        values = np.concatenate(
            [np.zeros(0)]
            + [
                first_values(positions, value_cells, cells)
                for value_cells, cells in zip(places.value_cells, places.cells)
            ]
        )
    elif coloring.on is FieldLocation.CORNERS:
        geometry = results.whole(source)
        values = np.concatenate(
            [np.zeros(0)]
            + [
                _part_corner_values(geometry, source.mesh, positions, part)
                for part in range(len(geometry.places.in_body))
            ]
        )
    else:
        assert_never(coloring.on)
    body: bytes = values.astype("<f4").tobytes()
    return body


def _part_corner_values(
    geometry: _Geometry, mesh: Mesh, positions: NDArray[Any], part: int
) -> NDArray[Any]:
    """Get the positions at each corner of a part's triangles, then of its segments."""
    cells, value_cells = geometry.places.cells[part], geometry.places.value_cells[part]
    triangle_count, points = _part_points(geometry, part)
    corners = _part_corners(mesh, cells, triangle_count, points)
    if value_cells is cells:
        return first_values(positions, corners, corners)
    value_corners = _part_corners(mesh, value_cells, triangle_count, points)
    return first_values(positions, value_corners, corners)


def _part_points(geometry: _Geometry, part: int) -> tuple[int, NDArray[Any]]:
    """Get a part's count of triangles, and the points of its triangles, then of its segments.

    The points are the mesh's numbers, one per corner.
    """
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    triangles_at, triangle_count, segments_at, segment_count = geometry.places.in_body[part]
    triangles = _unpacked(geometry.body, triangles_at, triangle_count, 3)
    segments = _unpacked(geometry.body, segments_at, segment_count, 2)
    numbers = np.concatenate([triangles.reshape(-1), segments.reshape(-1)])
    return triangle_count, geometry.places.used[numbers]


def _part_corners(
    mesh: Mesh, cells: NDArray[Any], triangle_count: int, points: NDArray[Any]
) -> NDArray[Any]:
    """Get the cells' corner at each point of a part's triangles, then of its segments."""
    import numpy as np  # noqa: PLC0415 (the mesh extra's: a mesh view comes with it)

    corner_cells = np.concatenate(
        [np.repeat(cells[:triangle_count], 3), np.repeat(cells[triangle_count:], 2)]
    )
    return corner_numbers(mesh, corner_cells, points)


def _make_deformation(results: _MeshResults, source: _Source, displacement: NDArray[Any]) -> bytes:
    """Get how far the deformation moves each point of the geometry.

    Little-endian float32 x, y, z, in the order of the geometry's points: the page adds them,
    times the scale, to the points, so that a change of the scale fetches nothing.
    """
    used = results.places(source, "deformation").used
    body: bytes = displacement[used].astype("<f4").tobytes()
    return body


#: the digits of a camera's move: a number of a million of them would take seconds to read
_MAX_MOVE_DIGITS = 15


def _vector_field(form: Mapping[str, str], name: str) -> list[float]:
    return [float(component) for component in form.get(name, "").split(",")]


class _KeptGeometry:
    """The last geometry that a mesh view made: its places, and its body while it can serve."""

    def __init__(self, version: str, geometry: _Geometry) -> None:
        self.version = version
        self.places = geometry.places
        self.body: bytes | None = geometry.body
        #: who read the places since the geometry was made
        self.readers: set[Literal["field", "deformation"]] = set()

    def places_drawn(self, *, keeps_body: bool) -> _Places:
        """Get the places for a page that drew the geometry: its body has nobody left to serve."""
        if not keeps_body:
            self.body = None
        return self.places


class _MeshResults:
    """What a mesh view's renderer made, long to make again: the last of each kind.

    Apart from the renderer, which goes with its page (`WebRenderer.kept_state`): a request
    that makes a geometry meanwhile, outside the session's lock, still leaves it to the next one.
    """

    def __init__(self) -> None:
        #: the last geometry made. Read and changed under `_making`. A field's positions are
        #: only picked from the coloring kept below: they are made again at each request
        self._geometry: _KeptGeometry | None = None
        #: held while a geometry is made, outside the session's lock. One at a time: the page
        #: asks for the geometry and the field at once, and the field's request waits for the
        #: surfaces that the other makes rather than make them again
        self._making = threading.Lock()
        #: read under the session's lock only, with the view
        self.colorings = FieldColorings()
        self.displacements = MeshDisplacements()
        #: the last fit, and what it fits: the box of a large mesh's cells takes a while to find
        #: again, and each change of the view draws the fragment again. Under the session's lock
        self._fit: tuple[Mesh | None, NDArray[Any] | None, tuple[Any, ...], MeshFit] | None = None

    def fit(
        self,
        mesh: Mesh | None,
        groups: tuple[str, ...],
        other_cells: OtherCells,
        camera: CameraPreset | CameraSide | None,
        move: MeshMove | None,
    ) -> MeshFit:
        """Get `mesh_fit` of these values, the one kept if they didn't change."""
        displacement = None if move is None else move.displacement
        rest = None if move is None else (move.scale, move.fits_undeformed)
        inputs = (groups, other_cells, camera, rest)
        kept = self._fit
        # the mesh and the displacement by identity: a mesh has no equality, and an array
        # compares its values
        if kept is None or kept[0] is not mesh or kept[1] is not displacement or kept[2] != inputs:
            fit = mesh_fit(mesh, groups, other_cells, camera, move)
            kept = self._fit = (mesh, displacement, inputs, fit)
        return kept[3]

    def drop_fit(self) -> None:
        """Let go of the last fit, with its mesh and displacement, while no fit shows."""
        self._fit = None

    def body(self, source: _Source) -> bytes:
        """Get what the geometry's route answers, made again if the page had it before.

        The browser keeps it, so the server doesn't: it is most of what a session of a large
        mesh takes. A field on the cells' corners keeps it.
        """
        with self._making:
            kept = self._kept(source)
            body = source.geometry().body if kept.body is None else kept.body
            kept.body = body if source.has_corner_field else None
            return body

    def places(self, source: _Source, reader: Literal["field", "deformation"]) -> _Places:
        """Get where the geometry comes from, for the values of a field or a deformation.

        A page that opens asks for the geometry beside its first field and deformation, in any
        order. A browser that has the geometry from another session never asks for it: from a
        reader's second time, the body has nobody left to serve, but a field on the corners.
        """
        with self._making:
            kept = self._kept(source)
            if reader in kept.readers:
                return kept.places_drawn(keeps_body=source.has_corner_field)
            kept.readers.add(reader)
            return kept.places

    def places_drawn(self, source: _Source) -> _Places:
        """Get where the geometry that a page draws comes from, for what is under the pointer."""
        with self._making:
            return self._kept(source).places_drawn(keeps_body=source.has_corner_field)

    def whole(self, source: _Source) -> _Geometry:
        """Get the geometry with its body, which stays for the next step of the field."""
        with self._making:
            kept = self._kept(source)
            if kept.body is None:
                kept.body = source.geometry().body
            # the page showed its first field: the next one that needs no body drops it
            kept.readers |= {"field", "deformation"}
            return _Geometry(kept.body, kept.places)

    def _kept(self, source: _Source) -> _KeptGeometry:
        """Get the geometry kept, the one of `source`, made if it isn't. `_making` is held."""
        kept = self._geometry
        if kept is None or kept.version != source.version:
            kept = self._geometry = _KeptGeometry(source.version, source.geometry())
        return kept


class _Picked(NamedTuple):
    """A face or a segment that a page names by its place in the geometry."""

    #: its part's place: a shown group's, then the other cells'
    part: int
    #: its own among the part's triangles, then its segments
    face: int
    #: that of its point nearest to the pointer, among the geometry's
    point: int

    @classmethod
    def read(cls, form: Mapping[str, str]) -> _Picked:
        """Read a page's fields; raise `UnknownPlaceError` for one not a number from 0."""
        texts = [form.get(name, "") for name in cls._fields]
        if not all(map(is_index, texts)):
            raise UnknownPlaceError(texts)
        return cls(*map(int, texts))

    def spot(self, mesh: Mesh, places: _Places) -> MeshSpot:
        """Get the mesh's numbers there; raise `UnknownPlaceError` for one not in the geometry."""
        if (
            self.part >= len(places.cells)
            or self.face >= len(places.cells[self.part])
            or self.point >= len(places.used)
        ):
            raise UnknownPlaceError(self)
        cell, point = int(places.cells[self.part][self.face]), int(places.used[self.point])
        if not has_point(mesh, cell, point):
            raise UnknownPlaceError(self)
        return MeshSpot(cell, int(places.value_cells[self.part][self.face]), point)


class WebMeshRenderer(WebRenderer[MeshViewLike]):
    """A mesh that the page's script draws with three.js, from surfaces of the session's route.

    The fragment holds what the script needs but the geometry, as JSON: the geometry's
    version, the parts' colors in both themes, the camera. The script fetches the geometry
    only when its version changes, so a change of edges, camera, title or height sends no
    surface again. A field's positions on the scale come as data of their own (`data_at`), at a
    version of their own, so a change of field sends no surface either. The legend is HTML,
    under the canvas. The script draws the view's image itself, from the canvas and from the
    title and the legend's colors and ticks in the JSON: no route.
    """

    _role = "mesh"
    is_labelable = False

    def __init__(self, view: MeshViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "title",
                    "mesh",
                    "description",
                    "shown_groups",
                    "other_cells",
                    "edges",
                    "edge_width",
                    "edge_color",
                    "orientation_axes",
                    "camera",
                    "height",
                    "shown_field",
                    "shown_component",
                    "field_range",
                    "color_scale",
                    "magnitude_text",
                    "value_format",
                    "deformation",
                    "deformation_scale",
                    "undeformed",
                    "save_image_text",
                    "hover_texts",
                ),
                self._mark_dirty,
            )
        )
        self._results = _MeshResults()
        #: the page's last move of the camera that `camera` holds, by the page's number
        self._move = 0

    @override
    def kept_state(self) -> object | None:
        mesh = self._view.mesh
        return None if mesh is None else (mesh, self._results)

    @override
    def restore_state(self, state: Any) -> None:
        mesh, results = state
        if mesh is self._view.mesh:  # else another one's, which would stay in memory with them
            self._results = results

    def _coloring(self) -> FieldColoring | None:
        view = self._view
        return self._results.colorings.coloring(
            view.mesh,
            view.shown_field,
            view.shown_component,
            view.field_range,
            view.color_scale,
            view.magnitude_text,
        )

    def _shown_field(self) -> tuple[str, Mesh, FieldColoring] | None:
        """Get the version of the field shown, its mesh and its coloring; None without one."""
        view = self._view
        mesh = view.mesh
        coloring = self._coloring()
        if mesh is None or coloring is None:
            return None
        geometry_version = _geometry_version(mesh, view.shown_groups, view.other_cells)
        return _field_version(geometry_version, mesh, view, coloring), mesh, coloring

    def _field_spec(self) -> dict[str, Any] | None:
        """Get how the field shown is drawn: its version, its colors, the grey of no value."""
        shown = self._shown_field()
        if shown is None:
            return None
        version, _mesh, coloring = shown
        return {
            "version": version,
            "on": coloring.on.value,
            "table": mesh_table(self._view.color_scale),
            "nan_colors": [MESH_OTHER_GREY[False], MESH_OTHER_GREY[True]],
        }

    def _shown_deformation(self) -> tuple[str, Mesh, NDArray[Any]] | None:
        """Get the deformation's version, the mesh and its displacement.

        None without a deformation that moves the points.
        """
        view = self._view
        mesh = view.mesh
        displacement = self._results.displacements.displacement(mesh, view.deformation)
        if mesh is None or displacement is None:
            return None
        assert view.deformation is not None  # a displacement comes of a field
        geometry_version = _geometry_version(mesh, view.shown_groups, view.other_cells)
        # the field's values alone: the scale is the page's to apply
        parts = [geometry_version, mesh.fields[view.deformation].digest]
        version = hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]
        return version, mesh, displacement

    def _deformation_spec(self) -> dict[str, Any] | None:
        """Get the deformation's version, which its route gives, and its scale."""
        shown = self._shown_deformation()
        if shown is None:
            return None
        return {"version": shown[0], "scale": self._view.deformation_scale}

    def _undeformed_spec(self) -> dict[str, Any] | None:
        """Get how the page draws the mesh before its deformation, from the geometry it has."""
        undeformed = self._view.undeformed
        if undeformed is None:
            return None
        if isinstance(undeformed, UndeformedEdges):
            shape = "edges"
        elif isinstance(undeformed, UndeformedSurface):
            shape = "surface"
        else:
            assert_never(undeformed)
        return {
            "shape": shape,
            "opacity": undeformed.opacity,
            "colors": [MESH_OTHER_GREY[False], MESH_OTHER_GREY[True]],
        }

    def _legend(self) -> Markup:
        coloring = self._coloring()
        if coloring is None or coloring.title == "":
            return Markup()
        # the full width, up to a bar's: a card centers a figure's children, at their own width
        return Html(
            '<div class="flex w-full flex-col gap-1" style="max-width:32rem" data-mesh-legend>'
            "{}</div>"
        ).format(
            color_legend_html(
                self._view.color_scale,
                coloring.title,
                coloring.low,
                coloring.high,
                self._view.value_format,
            )
        )

    def _image_spec(self) -> dict[str, Any]:
        """Get what the view's image shows besides the mesh: the title, the field's legend."""
        view = self._view
        coloring = self._coloring()
        legend = (
            None
            if coloring is None or coloring.title == ""
            else {
                "title": coloring.title,
                "stops": view.color_scale.stops(),
                "marks": ColorLegendView.marks(
                    view.color_scale, coloring.low, coloring.high, view.value_format
                ),
            }
        )
        return {"title": view.title, "legend": legend}

    def _parts(self) -> list[dict[str, Any]]:
        """Get how each part is drawn: the groups shown, then the other cells, or the mesh."""
        view = self._view
        edges = view.edges
        groups = view.shown_groups
        parts = [
            {
                "colors": [series_color(index, is_dark=False), series_color(index, is_dark=True)],
                "opacity": 1.0,
                "edges": edges,
                "group": True,
            }
            for index in range(max(1, len(groups)))
        ]
        if len(groups) > 0 and view.other_cells is not OtherCells.HIDDEN:
            transparent = view.other_cells is OtherCells.TRANSPARENT
            parts.append(
                {
                    "colors": [MESH_OTHER_GREY[False], MESH_OTHER_GREY[True]],
                    "opacity": MESH_OTHER_OPACITY if transparent else 1.0,
                    "edges": False,
                    "group": False,
                }
            )
        return parts

    def _camera_spec(self) -> dict[str, Any]:
        """Get the view's own camera, or what the script fits at its canvas's width."""
        view = self._view
        camera = view.camera
        if isinstance(camera, MeshCamera):
            self._results.drop_fit()
            return {
                "camera": {
                    "position": camera.position,
                    "focal_point": camera.focal_point,
                    "view_up": camera.view_up,
                },
                "fit": None,
            }
        move = self._results.displacements.move(
            view.mesh,
            view.deformation,
            view.deformation_scale,
            fits_undeformed=view.undeformed is not None,
        )
        fit = self._results.fit(
            view.mesh,
            tuple(view.shown_groups),
            view.other_cells,
            camera,
            move,
        )
        return {
            "camera": None,
            "fit": {
                "focal_point": fit.focal_point,
                "direction": fit.direction,
                "view_up": fit.view_up,
                "spans": fit.spans,
            },
        }

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        mesh = view.mesh
        spec = json.dumps(
            {
                "version": None
                if mesh is None
                else _geometry_version(mesh, view.shown_groups, view.other_cells),
                "parts": self._parts(),
                "field": self._field_spec(),
                "deformation": self._deformation_spec(),
                "undeformed": self._undeformed_spec(),
                "edge_color": view.edge_color,
                "edge_width": view.edge_width,
                "line_width": MESH_LINE_WIDTH,
                **self._camera_spec(),
                "move": self._move,
                "view_angle": MESH_VIEW_ANGLE,
                "light": {"ambient": MESH_AMBIENT, "position": MESH_LIGHT_POSITION},
                "enabled": self.is_enabled,
                "axes": view.orientation_axes,
                "axis_colors": MESH_AXIS_COLORS,
                "image": self._image_spec(),
            },
            allow_nan=False,
            separators=(",", ":"),
        )
        label = Html(' aria-label="{}"').format(view.title) if view.title else Markup()
        return Html(
            '<figure {root} class="flex w-full flex-col gap-2">'
            '<div class="flex w-full items-center gap-2">{caption}'
            '<button type="button" class="btn btn-ghost btn-xs" data-mesh-png{disabled}>'
            "{save_image_text}</button>{enlarge}</div>"
            '<div data-mesh="{spec}" data-widget="{widget}" data-enlarge-body role="region"{label}'
            ' aria-describedby="{widget}-description" tabindex="0" class="bg-base-100"'
            ' style="height:{height}px;position:relative;width:100%"></div>{legend}'
            '<p id="{widget}-description" class="sr-only">{description}</p></figure>'
        ).format(
            legend=self._legend(),
            root=self._root_attributes(oob=oob),
            caption=Html(
                '<figcaption class="min-w-0 flex-1" data-mesh-title>{}</figcaption>'
            ).format(view.title)
            if view.title
            else Markup('<span class="min-w-0 flex-1" data-mesh-title></span>'),
            save_image_text=view.save_image_text,
            enlarge=self._enlarge_html(),
            disabled=Markup("") if self.is_enabled else Markup(" disabled"),
            spec=spec,
            widget=self.widget_id,
            label=label,
            height=view.height,
            description=view.description,
        )

    def _source(self, mesh: Mesh) -> _Source:
        """Get what the view's surfaces are made from, `mesh` its own."""
        view = self._view
        version = _geometry_version(mesh, view.shown_groups, view.other_cells)
        coloring = self._coloring()
        has_corner_field = coloring is not None and coloring.on is FieldLocation.CORNERS
        return _Source(version, mesh, tuple(view.shown_groups), view.other_cells, has_corner_field)

    @override
    def data_at(self, name: str, version: str) -> Callable[[], bytes] | None:
        if name == "geometry":
            return self._geometry_at(version)
        if name == "field":
            return self._field_at(version)
        if name == "deformation":
            return self._deformation_at(version)
        return None

    def _geometry_at(self, version: str) -> Callable[[], bytes]:
        """Get what makes the geometry at `version`, or raise `OutdatedDataError`.

        Called under the session's lock, which guards the view: it takes what the geometry
        is made from. The call it gives makes the geometry outside the lock, from those values.
        """
        mesh = self._view.mesh
        if mesh is None:
            raise OutdatedDataError
        source = self._source(mesh)
        if source.version != version:
            raise OutdatedDataError
        return functools.partial(self._results.body, source)

    def _field_at(self, version: str) -> Callable[[], bytes]:
        """Get what makes the field's positions at `version`, or raise `OutdatedDataError`.

        Called under the session's lock, as `_geometry_at` is: the call it gives makes the
        positions outside the lock, from the values it took.
        """
        shown = self._shown_field()
        if shown is None or shown[0] != version:
            raise OutdatedDataError
        _version, mesh, coloring = shown
        return functools.partial(_make_field, self._results, self._source(mesh), coloring)

    def _deformation_at(self, version: str) -> Callable[[], bytes]:
        """Get what makes the deformation at `version`, or raise `OutdatedDataError`.

        Called under the session's lock, as `_geometry_at` is: the call it gives makes the
        displacements outside the lock, from the values it took.
        """
        shown = self._shown_deformation()
        if shown is None or shown[0] != version:
            raise OutdatedDataError
        _version, mesh, displacement = shown
        return functools.partial(_make_deformation, self._results, self._source(mesh), displacement)

    @override
    def text_at(self, query: Mapping[str, str]) -> Callable[[], str]:
        """Get what makes the text of a place of the image; raise `OutdatedDataError`.

        `query` has the place, the geometry's version and the field's, "" without a field: the
        text is that of the image that the page shows. Called under the session's lock, as
        `_geometry_at` is: the call it gives reads the values outside the lock, as it may make the
        surfaces first. Both raise `UnknownPlaceError` for a place that the geometry lacks.
        """
        view = self._view
        mesh = view.mesh
        picked = _Picked.read(query)
        source = None if mesh is None else self._source(mesh)
        field = self._shown_field()
        if (
            mesh is None
            or source is None
            or source.version != query.get("version")
            or ("" if field is None else field[0]) != query.get("field")
        ):
            raise OutdatedDataError
        text = MeshHoverText(
            mesh,
            view.shown_field,
            view.shown_component,
            view.magnitude_text,
            dict(view.hover_texts),
        )
        return lambda: text.at(picked.spot(mesh, self._results.places_drawn(source)))

    @override
    def work_before(
        self, event: str, form: Mapping[str, str]
    ) -> Callable[[], Callable[[], None]] | None:
        source = self._clicked_source(form) if event == "click" else None
        if source is None:
            return None

        def find_places() -> Callable[[], None]:
            # the surfaces, made again if they are no longer kept: long for a large mesh
            places = self._results.places_drawn(source)
            return functools.partial(self._click, form, places)

        return find_places

    def _clicked_source(self, form: Mapping[str, str]) -> _Source | None:
        """Get the source of the image clicked; None for one that the view no longer shows."""
        mesh = self._view.mesh
        source = None if mesh is None else self._source(mesh)
        return None if source is None or source.version != form.get("version") else source

    def _click(self, form: Mapping[str, str], places: _Places) -> None:
        view = self._view
        source = self._clicked_source(form)
        if source is None:
            return
        mesh = source.mesh
        try:
            picked = _Picked.read(form)
            spot = picked.spot(mesh, places)
        except UnknownPlaceError:
            raise UnsupportedEventError(self, "click") from None
        groups = view.shown_groups
        group = groups[picked.part] if picked.part < len(groups) else None
        view.clicked.emit(mesh_pick(mesh, spot.cell, spot.point, group))

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a disabled view's events: refused before, by `takes_events`
        if event == "click":
            return  # on an image that the view no longer shows: `work_before` has the others
        if event != "camera":
            super().dispatch(event, form)
        try:
            camera = MeshCamera(
                position=_vector_field(form, "position"),
                focal_point=_vector_field(form, "focal_point"),
                view_up=_vector_field(form, "view_up"),
            )
        except ValueError:
            raise UnsupportedEventError(self, event) from None
        move = form.get("move", "")
        if not (move.isascii() and move.isdecimal() and len(move) <= _MAX_MOVE_DIGITS):
            raise UnsupportedEventError(self, event)
        self._move = int(move)
        if take_fields(self, self._view, camera=camera):
            self._view.camera_changed.emit()


class DrawingViewLike(ViewLike, Protocol):
    shapes: list[Shape]
    bounds: tuple[float, float, float, float] | None
    description: str
    height: int | None


#: a drawing's lines, an arrow head's length and a text's size, in pixels at any scale
_DRAWING_LINE_WIDTHS: Final = {LineWeight.LIGHT: 1, LineWeight.NORMAL: 2, LineWeight.HEAVY: 4}
_DRAWING_ARROW_HEAD: Final = 11.0
#: how far a dimension's ticks reach on each side of its line, and its label stands from it
_DRAWING_DIMENSION_TICK: Final = 6.0
_DRAWING_DIMENSION_LABEL_GAP: Final = 14.0
_DRAWING_FONT_SIZE: Final = 13
#: the height of a drawing whose view has none, in pixels
_DRAWING_HEIGHT: Final = 288


def _drawing_dashes(style: LineStyle) -> Optional[str]:
    """Get a shape's dash pattern in `style`, as SVG's `stroke-dasharray`; None: solid."""
    if style is LineStyle.SOLID:
        return None
    if style is LineStyle.DASHED:
        return "8 5"
    if style is LineStyle.DOTTED:
        return "2 4"
    if style is LineStyle.DASH_DOT:
        return "8 4 2 4"
    assert_never(style)


_DRAWING_ANCHORS: Final = {
    TextAnchor.START: "start",
    TextAnchor.MIDDLE: "middle",
    TextAnchor.END: "end",
}


#: a hatch's tile, in pixels: its lines are as far apart as Qt's
_DRAWING_HATCH_TILE: Final = 8


def _hatch_lines(pattern: FillPattern) -> str | None:
    """Get the lines of a pattern's tile, as a path; None for a solid fill.

    Each diagonal goes on past the tile's corners, so that the tiles join without a gap.
    """
    rising = "M-2,2 L2,-2 M0,8 L8,0 M6,10 L10,6"
    falling = "M-2,6 L2,10 M0,0 L8,8 M6,-2 L10,2"
    if pattern is FillPattern.SOLID:
        return None
    if pattern is FillPattern.HATCHED:
        return rising
    if pattern is FillPattern.BACK_HATCHED:
        return falling
    if pattern is FillPattern.CROSS_HATCHED:
        return f"{rising} {falling}"
    assert_never(pattern)


def _svg_number(value: float) -> str:
    return format(value, ".7g")


class WebDrawingRenderer(WebRenderer[DrawingViewLike]):
    """A drawing as SVG made from the validated shapes, with no script.

    The element keeps the area's proportions, so that percentages of it place a point. The
    geometry scales in a nested `<svg>` with a `viewBox`, its strokes not scaling. A text, an
    arrow head and a dimension's ticks stand at a percentage, in pixels, so they keep their size.
    """

    _role = "drawing"
    is_labelable = False

    def __init__(self, view: DrawingViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(("shapes", "bounds", "description", "height"), self._mark_dirty)
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        bounds = DrawingView.shown_bounds(view.shapes, view.bounds)
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        shown_height = _DRAWING_HEIGHT if view.height is None else int(view.height)
        return Html(
            '<div {root_attributes} style="width: min(100%, {width}px);'
            ' aspect-ratio: {ratio}; margin-inline: auto">'
            '<svg role="img" aria-label="{description}" width="100%" height="100%"'
            ' overflow="visible" style="display: block">{shapes}</svg></div>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            width=_svg_number(shown_height * width / height),
            ratio=f"{_svg_number(width)} / {_svg_number(height)}",
            description=DrawingView.shown_description(view.description, view.shapes),
            shapes=Markup("").join(
                self._shape_html(shape, bounds, index) for index, shape in enumerate(view.shapes)
            ),
        )

    def _shape_html(
        self, shape: Shape, bounds: tuple[float, float, float, float], index: int
    ) -> Markup:
        if isinstance(shape, (PolygonShape, CircleShape)) and shape.fill:
            lines = _hatch_lines(shape.fill_pattern)
            if lines is not None:
                return self._hatch_html(shape, bounds, f"{self.widget_id}-hatch-{index}", lines)
        if isinstance(shape, TextShape):
            return (
                self._text_html(shape, bounds)
                if DrawingView.in_bounds(shape.position, bounds)
                else Markup()
            )
        if isinstance(shape, DimensionShape):
            return self._dimension_html(shape, bounds)
        if not isinstance(shape, ArrowShape):
            return self._geometry_html(shape, bounds)
        shaft = self._arrow_shaft(shape, bounds)
        line = (
            Markup()
            if shaft is None
            else self._geometry_html(
                LineShape(shape.start, shaft, shape.color, shape.style, shape.weight), bounds
            )
        )
        return line + (
            self._arrow_head_html(shape, bounds)
            if DrawingView.in_bounds(shape.end, bounds)
            else Markup()
        )

    def _geometry_html(self, shape: Shape, bounds: tuple[float, float, float, float]) -> Markup:
        element = self._element_html(shape, bounds)
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        # one `viewBox` a shape: a later text or head is drawn over an earlier line, in order.
        # Its overflow stays hidden: what is out of the bounds doesn't cover the page
        return Html(
            '<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none">{element}</svg>'
        ).format(width=_svg_number(width), height=_svg_number(height), element=element)

    def _hatch_html(
        self,
        shape: PolygonShape | CircleShape,
        bounds: tuple[float, float, float, float],
        hatch_id: str,
        lines: str,
    ) -> Markup:
        """Get a hatched shape: its inside, then its line.

        A pattern in the drawing's `viewBox` would scale with it. The hatch is in the page's
        pixels instead, on a rectangle over the whole drawing, clipped to the shape: its points
        are shares of the rectangle, which needs no `viewBox`. A mask would cost about ten
        times as much to paint.
        """
        width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]

        def share(point: tuple[float, float]) -> tuple[str, str]:
            return (
                _svg_number((point[0] - bounds[0]) / width),
                _svg_number((bounds[3] - point[1]) / height),
            )

        if isinstance(shape, PolygonShape):
            inside = Html('<polygon points="{}"/>').format(
                " ".join(",".join(share(point)) for point in shape.points)
            )
        else:
            x, y = share(shape.center)
            inside = Html('<ellipse cx="{}" cy="{}" rx="{}" ry="{}"/>').format(
                x, y, _svg_number(shape.radius / width), _svg_number(shape.radius / height)
            )
        return Html(
            '<defs><pattern id="{hatch_id}-pattern" width="{tile}" height="{tile}"'
            ' patternUnits="userSpaceOnUse">'
            '<path d="{lines}" stroke="{color}" stroke-width="1" fill="none"/></pattern>'
            '<clipPath id="{hatch_id}-clip" clipPathUnits="objectBoundingBox">{inside}</clipPath>'
            '</defs><rect width="100%" height="100%" fill="url(#{hatch_id}-pattern)"'
            ' clip-path="url(#{hatch_id}-clip)"/>{line}'
        ).format(
            hatch_id=hatch_id,
            tile=_DRAWING_HATCH_TILE,
            lines=lines,
            color=shape.fill_color or shape.color or "currentColor",
            inside=inside,
            line=self._geometry_html(shape, bounds),
        )

    def _arrow_shaft(
        self, shape: ArrowShape, bounds: tuple[float, float, float, float]
    ) -> tuple[float, float] | None:
        """Get where an arrow's line stops, inside its head; None if the head covers it.

        As on Qt, its blunt end must not pass the tip. The scale on the page is known only
        to the browser: this is the largest it can be, the head's length at the view's height.
        """
        dx, dy = shape.end[0] - shape.start[0], shape.end[1] - shape.start[1]
        length = math.hypot(dx, dy)
        height = _DRAWING_HEIGHT if self._view.height is None else int(self._view.height)
        head = _DRAWING_ARROW_HEAD * (bounds[3] - bounds[1]) / height
        if length <= head:
            return None
        return shape.end[0] - dx / length * head / 2, shape.end[1] - dy / length * head / 2

    def _element_html(self, shape: Shape, bounds: tuple[float, float, float, float]) -> Markup:
        assert not isinstance(shape, (TextShape, ArrowShape, DimensionShape))  # drawn on their own
        fill = "none"
        if (
            isinstance(shape, (PolygonShape, CircleShape))
            and shape.fill
            # a hatch is drawn apart, under the line
            and shape.fill_pattern is FillPattern.SOLID
        ):
            fill = shape.fill_color or shape.color or "currentColor"
        paint = self._stroke(shape, fill)

        def local(point: tuple[float, float]) -> tuple[str, str]:
            return _svg_number(point[0] - bounds[0]), _svg_number(bounds[3] - point[1])

        if isinstance(shape, LineShape):
            (x1, y1), (x2, y2) = local(shape.start), local(shape.end)
            return Html('<line x1="{}" y1="{}" x2="{}" y2="{}" {}/>').format(x1, y1, x2, y2, paint)
        if isinstance(shape, CircleShape):
            x, y = local(shape.center)
            radius = _svg_number(shape.radius)
            return Html('<circle cx="{}" cy="{}" r="{}" {}/>').format(x, y, radius, paint)
        points = " ".join(",".join(local(point)) for point in shape.points)
        tag = "polygon" if isinstance(shape, PolygonShape) else "polyline"
        return Html('<{} points="{}" {}/>').format(tag, points, paint)

    @staticmethod
    def _stroke(shape: Shape, fill: str = "none") -> Markup:
        """Get the attributes that paint a shape's line."""
        assert not isinstance(shape, TextShape)  # has no line
        dashes = _drawing_dashes(shape.style)
        return Html(
            'stroke="{color}" fill="{fill}" stroke-width="{width}"'
            ' vector-effect="non-scaling-stroke"{dashes}'
        ).format(
            color=shape.color or "currentColor",
            fill=fill,
            width=_DRAWING_LINE_WIDTHS[shape.weight],
            dashes=Markup("") if dashes is None else Html(' stroke-dasharray="{}"').format(dashes),
        )

    def _tick_html(
        self,
        shape: DimensionShape,
        end: tuple[float, float],
        tick: tuple[float, float],
        bounds: tuple[float, float, float, float],
    ) -> Markup:
        x, y = self._percent(end, bounds)
        return Html(
            '<svg x="{x}" y="{y}" overflow="visible">'
            '<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" {paint}/></svg>'
        ).format(
            x=x,
            y=y,
            x1=_svg_number(-tick[0]),
            y1=_svg_number(-tick[1]),
            x2=_svg_number(tick[0]),
            y2=_svg_number(tick[1]),
            paint=self._stroke(shape),
        )

    def _dimension_html(
        self, shape: DimensionShape, bounds: tuple[float, float, float, float]
    ) -> Markup:
        line = self._geometry_html(
            LineShape(shape.start, shape.end, shape.color, shape.style, shape.weight), bounds
        )
        across_x, across_y = shape.across()
        tick_x, tick_y = across_x * _DRAWING_DIMENSION_TICK, across_y * _DRAWING_DIMENSION_TICK
        ticks = Markup("").join(
            self._tick_html(shape, end, (tick_x, tick_y), bounds)
            for end in (shape.start, shape.end)
            if DrawingView.in_bounds(end, bounds)
        )
        label = shape.label()
        if not DrawingView.in_bounds(label.position, bounds):
            return line + ticks
        offset = (across_x * _DRAWING_DIMENSION_LABEL_GAP, across_y * _DRAWING_DIMENSION_LABEL_GAP)
        return line + ticks + self._text_html(label, bounds, offset)

    @staticmethod
    def _percent(
        point: tuple[float, float], bounds: tuple[float, float, float, float]
    ) -> tuple[str, str]:
        return (
            f"{_svg_number((point[0] - bounds[0]) / (bounds[2] - bounds[0]) * 100)}%",
            f"{_svg_number((bounds[3] - point[1]) / (bounds[3] - bounds[1]) * 100)}%",
        )

    def _arrow_head_html(
        self, shape: ArrowShape, bounds: tuple[float, float, float, float]
    ) -> Markup:
        x, y = self._percent(shape.end, bounds)
        # the page's y goes down: only the direction counts, the scale being the same
        tail = (shape.start[0] - shape.end[0], shape.end[1] - shape.start[1])
        left, right = DrawingView.arrow_head(tail, (0.0, 0.0), _DRAWING_ARROW_HEAD)
        corners = f"0,0 {_svg_number(left[0])},{_svg_number(left[1])}"
        corners += f" {_svg_number(right[0])},{_svg_number(right[1])}"
        return Html(
            '<svg x="{x}" y="{y}" overflow="visible"><polygon points="{corners}" fill="{color}"/>'
            "</svg>"
        ).format(x=x, y=y, corners=corners, color=shape.color or "currentColor")

    def _text_html(
        self,
        shape: TextShape,
        bounds: tuple[float, float, float, float],
        offset: tuple[float, float] = (0.0, 0.0),
    ) -> Markup:
        x, y = self._percent(shape.position, bounds)
        classes = _ROLE_MARKUP[shape.role][1]
        return Html(
            '<text x="{x}" y="{y}" dx="{dx}" dy="{dy}" text-anchor="{anchor}"'
            ' dominant-baseline="central"'
            ' font-size="{size}" fill="{color}"{classes}>{text}</text>'
        ).format(
            x=x,
            y=y,
            dx=_svg_number(offset[0]),
            dy=_svg_number(offset[1]),
            anchor=_DRAWING_ANCHORS[shape.anchor],
            size=_DRAWING_FONT_SIZE,
            color=shape.color or "currentColor",
            # a label's of this role: its size, its weight, and the `currentColor` of `fill`
            classes=Html(' class="{}"').format(classes) if classes else Markup(),
            text=shape.text,
        )
