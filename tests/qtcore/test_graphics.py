"""Tests of the Qt map."""

from __future__ import annotations

import http.server
import re
import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING, Optional

import attrs
import pytest
from qtpy.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QObject, QPoint, QPointF, Qt, QUrl
from qtpy.QtGui import QColor, QImage, QMouseEvent
from qtpy.QtQml import QQmlExpression
from qtpy.QtWidgets import QApplication
from typing_extensions import override

from composeui.core.colorscale import ColorScale
from composeui.core.registry import RendererType
from composeui.core.view import (
    CountryOutlines,
    MapArea,
    MapMarker,
    MapPoint,
    MapView,
    TileServer,
    define_view,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets import qmap
from composeui.qtcore.widgets.qmap import QMap
from tests.maps import (
    HEXAGON,
    AreasMapMainView,
    HexagonsMapMainView,
    MapMainView,
    SelectingMapMainView,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from pathlib import Path

    from pytestqt.qtbot import QtBot


def test_map_renders_points_and_syncs_the_viewport(qtbot: QtBot) -> None:
    view = MapMainView()
    view.map.render(RendererType.QT)
    assert isinstance(view.map.renderer, QtWidgetRenderer)
    widget = view.map.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 440)
    widget.show()
    assert not widget.map.errors()
    assert widget.root.property("latitude") == 40.73
    assert widget.root.property("longitude") == -73.98
    assert widget.root.property("zoom") == 11
    assert widget.map.height() == 400

    widget.map.setFocus()
    widget.activateWindow()
    qtbot.waitUntil(widget.map.hasFocus)
    qtbot.keyClick(widget.map, Qt.Key.Key_Plus)
    assert view.map.zoom == 12
    assert view.result.text.startswith("Zoom 12;")
    view.map.renderer.render()
    assert widget.root.property("zoom") == 12

    image = widget.map.grabFramebuffer()
    assert not image.isNull()
    color = image.pixelColor(image.width() // 2, image.height() // 2)
    assert color.blue() > color.green() > color.red()
    qtbot.keyClick(widget.map, Qt.Key.Key_Right)
    center = view.map.center
    assert center is not None
    assert center.longitude > -73.98
    assert center.latitude == pytest.approx(40.73)
    view.map.center = MapPoint(latitude=48.86, longitude=2.35)
    view.map.zoom = 12
    view.map.points = [MapPoint(latitude=48.86, longitude=2.35)]
    assert widget.root.property("latitude") == 48.86
    assert widget.root.property("longitude") == 2.35
    assert widget.root.property("zoom") == 12
    assert widget.root.property("points") == [[48.86, 2.35]]
    view.map.height = 250
    view.map.user_agent = "ComposeUI test"
    # a new component, which gets the points again
    assert widget.root.property("points") == [[48.86, 2.35]]
    assert widget.map.height() == 250
    assert widget.root.property("latitude") == 48.86
    assert widget.root.property("zoom") == 12


def _channel(widget: QMap, x: int) -> int | None:
    """Get the channel, 0 for red to 2 for blue, that leads at `x` on the middle row, if any."""
    image = widget.map.grabFramebuffer()
    color = image.pixelColor(x, image.height() // 2)
    channels = [color.red(), color.green(), color.blue()]
    first = max(range(3), key=channels.__getitem__)
    others = [value for index, value in enumerate(channels) if index != first]
    return first if channels[first] - max(others) > 50 else None


def _shown_map(qtbot: QtBot, view: MapView) -> QMap:
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 440)
    widget.show()
    return widget


#: the longitude of a point 10 pixels left of a 640-pixel map at zoom 12 around 2.35
_LEFT_OF_MAP = 2.35 - 330 / (256 * 2**12) * 360


def test_map_draws_its_points_in_order_by_value_and_radius_under_their_text(
    qtbot: QtBot,
) -> None:
    view = MapView(
        background=None,
        zoom=12,
        center=MapPoint(latitude=48.86, longitude=2.35),
        points=[
            MapMarker(latitude=48.86, longitude=2.35, value=0, radius=16, text="Below"),
            MapMarker(latitude=48.86, longitude=2.35, value=10, radius=8, text="<b>On top</b>"),
            # off the map, but its radius reaches into it
            MapMarker(latitude=48.86, longitude=_LEFT_OF_MAP, value=0, radius=16),
        ],
        color_scale=ColorScale(("#ff0000", "#00ff00")),
        legend_title="Depth (km)",
        value_format="{:.0f} km",
    )
    widget = _shown_map(qtbot, view)
    middle = widget.map.width() // 2
    # the last point on top, in green; the first one's red around it
    qtbot.waitUntil(lambda: _channel(widget, middle) == 1)
    assert _channel(widget, middle + 12) == 0
    assert _channel(widget, 3) == 0
    assert widget.legend.isVisible()

    center = widget.map.rect().center()
    qtbot.mouseMove(widget.map, center + QPoint(2, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "<b>On top</b>")
    label = widget.root.findChild(QObject, "hoverLabel")
    assert label is not None
    text_format = QQmlExpression(widget.map.rootContext(), label, "textFormat + 0")
    assert text_format.evaluate()[0] == 0  # Text.PlainText: never as rich text
    qtbot.mouseMove(widget.map, center + QPoint(12, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "Below")
    # out of the map; an event of its own, as a button that another test left down keeps the
    # pointer's moves in the widget that it pressed
    QApplication.sendEvent(widget.map, QEvent(QEvent.Type.Leave))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "")

    view.color_scale = ColorScale(("#00ff00", "#0000ff"))
    qtbot.waitUntil(lambda: _channel(widget, middle) == 2)
    # an equal scale draws nothing, and lets go of the scale drawn: the next one is drawn
    view.color_scale = ColorScale(("#00ff00", "#0000ff"))
    view.color_scale = ColorScale(("#0000ff", "#ff0000"))
    qtbot.waitUntil(lambda: _channel(widget, middle) == 0)
    view.points = [MapPoint(latitude=48.86, longitude=2.35)]
    assert not widget.legend.isVisible()
    view.value_format = "{:.2f}"
    assert not widget.legend.isVisible()


def test_map_draws_opaque_points_in_the_colors_of_the_legend(qtbot: QtBot) -> None:
    view = MapView(
        background=None,
        zoom=12,
        center=MapPoint(latitude=48.86, longitude=2.35),
        points=[MapMarker(latitude=48.86, longitude=2.35, value=0, radius=16)],
        color_scale=ColorScale(("#c00000", "#00ff00"), low=0, high=1),
    )
    widget = _shown_map(qtbot, view)

    def middle() -> str:
        return widget.map.grabFramebuffer().pixelColor(widget.map.rect().center()).name()

    qtbot.waitUntil(lambda: _channel(widget, widget.map.width() // 2) == 0)
    assert middle() != "#c00000"  # translucent by default: mixed with the map behind
    # a new component, which draws the points again, as translucent as before
    view.user_agent = "Other app"
    qtbot.waitUntil(lambda: _channel(widget, widget.map.width() // 2) == 0)
    assert middle() != "#c00000"
    view.point_opacity = 1
    qtbot.waitUntil(lambda: middle() == "#c00000")


def test_a_click_selects_the_point_on_top_or_near_it(qtbot: QtBot) -> None:
    view = SelectingMapMainView()
    points: list[MapPoint] = []
    view.map.point_clicked.connect(points.append)
    widget = _shown_map(qtbot, view.map)
    middle = widget.map.width() // 2
    qtbot.waitUntil(lambda: _channel(widget, middle) == 0)
    assert _channel(widget, middle + 8) == 1  # the green point, around the red one

    def click(right: int) -> list[object]:
        """Click `right` pixels right of the center, and get the keys selected."""
        qtbot.mouseClick(
            widget.map,
            Qt.MouseButton.LeftButton,
            pos=widget.map.rect().center() + QPoint(right, 0),
        )
        return list(view.map.selected_keys)

    assert click(0) == ["top"]
    assert click(8) == ["top", "low"]
    # beside a point of radius 3, then too far from it
    assert click(46) == ["top", "low", "far"]
    assert click(55) == ["top", "low", "far"]
    assert click(-40) == ["top", "low", "far"]  # a point without a key
    assert click(0) == ["low", "far"]
    # the selected one is over the other now, and takes the click
    qtbot.waitUntil(lambda: _channel(widget, middle) == 1)
    assert click(0) == ["far"]
    qtbot.waitUntil(lambda: _channel(widget, middle) == 0)
    clicked = [point.key if isinstance(point, MapMarker) else None for point in points]
    assert clicked == ["top", "low", "far", None, "top", "low"]


def test_a_click_takes_the_point_that_came_since_the_last_paint(qtbot: QtBot) -> None:
    view = SelectingMapMainView()
    widget = _shown_map(qtbot, view.map)
    middle = widget.map.width() // 2
    qtbot.waitUntil(lambda: _channel(widget, middle) == 0)
    view.map.points = [MapMarker(latitude=48.86, longitude=2.35, key="new")]
    # sent at once, with no paint between
    qtbot.mouseClick(widget.map, Qt.MouseButton.LeftButton, pos=widget.map.rect().center())
    assert view.map.selected_keys == ["new"]


def test_map_rings_the_points_that_the_app_selects(qtbot: QtBot) -> None:
    view = SelectingMapMainView().map
    view.point_opacity = 0.5
    widget = _shown_map(qtbot, view)

    def color(right: int) -> str:
        position = widget.map.rect().center() + QPoint(right, 0)
        return widget.map.grabFramebuffer().pixelColor(position).name()

    qtbot.waitUntil(lambda: _channel(widget, widget.map.width() // 2) is not None)
    assert color(40) != "#ff0000"
    view.selected_keys = ["far"]
    qtbot.waitUntil(lambda: color(40) == "#ff0000")  # opaque
    assert color(40 + 6) == "#111827"
    # a new component marks them again
    view.user_agent = "Other app"
    qtbot.waitUntil(lambda: color(40) == "#ff0000")
    # and so do new points, by their keys
    view.points = [attrs.evolve(view.points[2], longitude=2.35)]
    qtbot.waitUntil(lambda: color(0) == "#ff0000")
    view.selected_keys = []
    qtbot.waitUntil(lambda: color(0) != "#ff0000")


def test_the_text_on_hover_is_that_of_the_selected_point_over_the_others(qtbot: QtBot) -> None:
    view = SelectingMapMainView().map
    view.selected_keys = ["low"]
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _channel(widget, widget.map.width() // 2) == 1)
    # from elsewhere: a move to where the last test left the pointer sends no event
    qtbot.mouseMove(widget.map, QPoint(1, 1))
    qtbot.mouseMove(widget.map, widget.map.rect().center() + QPoint(2, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "Low")


def _map_color(widget: QMap, right: int) -> str:
    """Get the color that a map shows at `right` pixels right of its center."""
    position = widget.map.rect().center() + QPoint(right, 0)
    return widget.map.grabFramebuffer().pixelColor(position).name()


def test_a_map_fits_its_points_again_once_the_app_changes_its_height(qtbot: QtBot) -> None:
    points = [MapPoint(latitude=40.0, longitude=-74.0), MapPoint(latitude=41.5, longitude=-73.0)]
    view = MapView(points=points, height=600)
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 640)
    widget.show()
    tall = widget.root.property("zoom")

    view.height = 150
    qtbot.waitUntil(lambda: widget.map.height() == 150)
    assert widget.root.property("zoom") < tall - 1


def test_a_map_paints_its_areas_under_its_points(qtbot: QtBot) -> None:
    view = AreasMapMainView().map
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 50) == "#2563eb")  # a point, without a value
    assert _map_color(widget, 80) == "#00ff00"
    assert _map_color(widget, -80) == "#ff0000"
    assert _map_color(widget, 140) == "#ff0000"  # its island
    assert _map_color(widget, -130) == "#9ca3af"  # no value
    background = _map_color(widget, 200)
    assert _map_color(widget, -40) == background  # a hole
    # both follow the user's pan
    widget.map.setFocus()
    qtbot.keyClick(widget.map, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: _map_color(widget, 10) == "#2563eb")
    assert _map_color(widget, 40) == "#00ff00"
    assert _map_color(widget, 100) == "#ff0000"
    # and the zoom, around the center
    view.zoom = 13
    qtbot.waitUntil(lambda: _map_color(widget, 200) == "#ff0000")
    assert _map_color(widget, 80) == "#00ff00"
    view.area_opacity = 0
    qtbot.waitUntil(lambda: _map_color(widget, 80) == background)
    view.user_agent = "Other app"  # a new component keeps the opacity
    qtbot.waitUntil(lambda: _map_color(widget, 20) == "#2563eb")
    assert _map_color(widget, 80) == background


def test_a_map_paints_hexagons_and_a_click_selects_one(qtbot: QtBot) -> None:
    view = HexagonsMapMainView().map
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 0) == "#00ff00")
    background = _map_color(widget, 200)
    # 100 pixels across, side by side
    assert [_map_color(widget, right) for right in (-54, -46, 46, 54, 146, 154)] == [
        background,
        *("#00ff00", "#00ff00", "#ff0000", "#ff0000"),
        background,
    ]
    qtbot.mouseClick(widget.map, Qt.MouseButton.LeftButton, pos=widget.map.rect().center())
    qtbot.waitUntil(lambda: view.selected_keys == [HEXAGON])


def test_a_map_outlines_the_areas_selected(qtbot: QtBot) -> None:
    view = AreasMapMainView().map
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 80) == "#00ff00")
    assert _map_color(widget, 0) != "#111827"
    view.selected_keys = ["east"]
    qtbot.waitUntil(lambda: _map_color(widget, 0) == "#111827")
    assert _map_color(widget, 3) == "#ffffff"  # seen on dark areas too
    view.user_agent = "Other app"  # a new component shows them again
    qtbot.waitUntil(lambda: _map_color(widget, 0) == "#111827")
    assert _map_color(widget, 80) == "#00ff00"
    # new values keep the selection, and other areas take it by their keys
    view.areas = [attrs.evolve(area, value=1) for area in view.areas]
    view.area_color_scale = ColorScale(("#ff0000", "#0000ff"), low=0, high=1)
    qtbot.waitUntil(lambda: _map_color(widget, 80) == "#0000ff")
    assert _map_color(widget, 0) == "#111827"
    view.zoom = 14  # as wide at each zoom
    qtbot.waitUntil(lambda: _map_color(widget, 5) == "#0000ff")
    assert _map_color(widget, 0) == "#111827"
    view.areas = view.areas[:1]
    qtbot.waitUntil(lambda: _map_color(widget, 0) != "#111827")


def test_a_map_shows_the_text_of_the_area_under_the_pointer_and_selects_it(qtbot: QtBot) -> None:
    view = AreasMapMainView().map
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 50) == "#2563eb")
    center = widget.map.rect().center()

    def hover(right: int, text: str) -> None:
        qtbot.mouseMove(widget.map, center + QPoint(right, 0))
        qtbot.waitUntil(lambda: widget.root.property("hoveredText") == text)

    qtbot.mouseMove(widget.map, QPoint(1, 1))
    hover(80, "East")
    hover(-80, "<b>West</b>")
    hover(-40, "")  # a hole
    hover(50, "Station")  # the point over the area
    hover(140, "<b>West</b>")
    hover(-130, "")  # no text

    def click(right: int) -> list[object]:
        position = center + QPoint(right, 0)
        qtbot.mouseClick(widget.map, Qt.MouseButton.LeftButton, pos=position)
        return list(view.selected_keys)

    assert click(80) == ["east"]
    assert click(50) == ["east"]  # the point, which has no key
    assert click(-40) == ["east"]
    assert click(140) == ["east", "west"]
    assert click(80) == ["west"]


def test_a_map_has_a_legend_for_its_areas_and_one_for_its_points(qtbot: QtBot) -> None:
    view = AreasMapMainView().map
    widget = _shown_map(qtbot, view)
    assert widget.area_legend.isVisible()
    assert not widget.legend.isVisible()
    view.area_value_format = "{:.2f}"
    assert widget.area_legend.title.text() == "Bikes"
    assert "0.00" in [text for _position, text in widget.area_legend.bar.marks]
    view.points = [MapMarker(latitude=48.86, longitude=2.35, value=3)]
    assert widget.legend.isVisible()
    view.areas = []
    assert not widget.area_legend.isVisible()
    view.area_value_format = "{:.1f}"  # nothing to write


def _box_area(west: float, east: float, text: str = "") -> MapArea:
    return MapArea(polygons=[[[(west, -5), (east, -5), (east, 5), (west, 5)]]], text=text)


def test_a_map_fits_the_areas_that_come_and_then_a_point_beside_them(qtbot: QtBot) -> None:
    view = MapView(background=None)
    widget = _shown_map(qtbot, view)
    view.areas = [_box_area(10, 20)]
    assert widget.root.property("longitude") == pytest.approx(15)
    view.points = [MapPoint(latitude=0, longitude=40)]
    assert widget.root.property("longitude") == pytest.approx(25)


def test_a_map_without_points_paints_and_names_the_areas_that_replace_others(
    qtbot: QtBot,
) -> None:
    view = MapView(
        background=None, center=MapPoint(latitude=0, longitude=0), zoom=4, area_opacity=1
    )
    view.areas = [_box_area(1, 20, "Before")]
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 100) == "#2563eb")
    center = widget.map.rect().center()
    qtbot.mouseMove(widget.map, QPoint(1, 1))
    qtbot.mouseMove(widget.map, center + QPoint(100, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "Before")
    view.areas = [_box_area(-20, -1, "After")]
    qtbot.waitUntil(lambda: _map_color(widget, -100) == "#2563eb")
    assert _map_color(widget, 100) != "#2563eb"
    qtbot.mouseMove(widget.map, center - QPoint(100, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "After")


def test_the_areas_follow_a_center_moved_on_one_axis(qtbot: QtBot) -> None:
    view = MapView(
        background=None, center=MapPoint(latitude=0, longitude=0), zoom=4, area_opacity=1
    )
    view.areas = [_box_area(-5, 5)]
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 0) == "#2563eb")
    view.center = MapPoint(latitude=0, longitude=8)
    qtbot.waitUntil(lambda: _map_color(widget, 0) != "#2563eb")
    view.center = MapPoint(latitude=0, longitude=0)
    qtbot.waitUntil(lambda: _map_color(widget, 0) == "#2563eb")
    view.center = MapPoint(latitude=8, longitude=0)
    qtbot.waitUntil(lambda: _map_color(widget, 0) != "#2563eb")


def test_a_map_paints_an_area_on_both_sides_of_the_date_line(qtbot: QtBot) -> None:
    ring = [(178, -1), (182, -1), (182, 1), (178, 1)]
    view = MapView(background=None, areas=[MapArea(polygons=[[ring]])], area_opacity=1)
    widget = _shown_map(qtbot, view)
    qtbot.waitUntil(lambda: _map_color(widget, 100) == "#2563eb")
    assert _map_color(widget, -100) == "#2563eb"


def test_map_draws_its_points_in_the_order_of_the_list(qtbot: QtBot) -> None:
    view = MapView(
        background=None,
        zoom=12,
        center=MapPoint(latitude=48.86, longitude=2.35),
        points=[
            MapMarker(latitude=48.86, longitude=2.35, value=value, radius=8, text=text)
            for value, text in [(0, "First"), (5, "Second"), (0, "Last")]
        ],
        color_scale=ColorScale(("#ff0000", "#00ff00")),
    )
    widget = _shown_map(qtbot, view)
    # the last point, red, over the olive one before it: not the points of a color together
    qtbot.waitUntil(lambda: _channel(widget, widget.map.width() // 2) == 0)
    qtbot.mouseMove(widget.map, widget.map.rect().center())
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "Last")


def test_map_shows_the_text_of_points_that_change_under_the_pointer(qtbot: QtBot) -> None:
    point = MapMarker(latitude=48.86, longitude=2.35, radius=16)
    view = MapView(
        background=None, zoom=12, center=MapPoint(latitude=48.86, longitude=2.35), points=[point]
    )
    widget = _shown_map(qtbot, view)
    middle = widget.map.width() // 2
    qtbot.waitUntil(lambda: _channel(widget, middle) == 2)  # blue: no value
    assert widget.root.property("texts") == []  # no search under the pointer
    qtbot.mouseMove(widget.map, widget.map.rect().center() + QPoint(2, 0))

    # the same point, drawn the same: only its text is new. A move that draws nothing: on Windows,
    # the first move can be to where the last test left the pointer, which sends no event.
    view.points = [attrs.evolve(point, text="Paris")]
    qtbot.mouseMove(widget.map, widget.map.rect().center() + QPoint(4, 0))
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "Paris")
    # a move before the next paint, sent at once, with no event between: the text of the point
    # drawn there, not of the new one
    view.points = [attrs.evolve(point, longitude=2.40, text="Lyon")]
    position = QPointF(widget.map.rect().center() + QPoint(3, 0))
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        position,
        QPointF(widget.map.mapToGlobal(position)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget.map, move)
    assert widget.root.property("hoveredText") == "Paris"
    view.points = [attrs.evolve(point, longitude=2.40, text="Paris")]
    qtbot.waitUntil(lambda: widget.root.property("hoveredText") == "")


def test_map_fits_late_points_and_resizes_until_the_user_chooses_a_viewport(qtbot: QtBot) -> None:
    view = MapView(background=None)
    events: list[tuple[MapPoint | None, float | None]] = []
    view.viewport_changed.connect(lambda: events.append((view.center, view.zoom)))
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 440)
    widget.show()
    assert widget.root.property("latitude") == 0
    assert widget.root.property("longitude") == 0

    view.points = [MapPoint(latitude=0, longitude=-10), MapPoint(latitude=0, longitude=10)]
    qtbot.waitUntil(lambda: widget.map.width() == widget.width())
    assert widget.root.property("longitude") == pytest.approx(0)
    zoom = widget.root.property("zoom")
    widget.resize(2 * widget.width() - 64, widget.height())
    qtbot.waitUntil(lambda: widget.root.property("zoom") > zoom)
    fitted_zoom = widget.root.property("zoom")
    assert fitted_zoom == pytest.approx(zoom + 1)

    view.center = MapPoint(latitude=0, longitude=10)
    assert widget.root.property("longitude") == 10
    assert widget.root.property("zoom") == pytest.approx(fitted_zoom - 1)
    view.zoom = 8
    assert widget.root.property("zoom") == 8
    view.center = None
    assert widget.root.property("longitude") == pytest.approx(0)
    assert widget.root.property("zoom") == 8
    view.zoom = None
    assert widget.root.property("zoom") == pytest.approx(fitted_zoom)
    assert events == []

    widget.activateWindow()
    widget.map.setFocus()
    qtbot.waitUntil(widget.map.hasFocus)
    qtbot.keyClick(widget.map, Qt.Key.Key_Plus)
    assert len(events) == 1
    center, chosen_zoom = events[0]
    assert center is not None
    assert chosen_zoom == pytest.approx(fitted_zoom + 1)
    view.points = [MapPoint(latitude=48.86, longitude=2.35)]
    widget.resize(640, 440)
    assert widget.root.property("latitude") == center.latitude
    assert widget.root.property("longitude") == center.longitude
    assert widget.root.property("zoom") == chosen_zoom

    view.center = None
    view.zoom = None
    assert widget.root.property("latitude") == 48.86
    assert widget.root.property("longitude") == 2.35
    assert widget.root.property("zoom") == 12
    assert len(events) == 1


@define_view
class _EquatorMap(MapView):
    """The app keeps the equator in the middle, and never zooms past 4."""

    center: Optional[MapPoint] = attrs.field(
        default=None,
        converter=lambda center: None if center is None else attrs.evolve(center, latitude=0),
    )
    zoom: Optional[float] = attrs.field(
        default=None, converter=lambda zoom: None if zoom is None else min(zoom, 4)
    )


def test_a_map_shows_the_viewport_that_the_app_s_converter_gives(qtbot: QtBot) -> None:
    view = _EquatorMap(background=None)
    events: list[tuple[MapPoint | None, float | None]] = []
    view.viewport_changed.connect(lambda: events.append((view.center, view.zoom)))
    widget = _shown_map(qtbot, view)
    view.center = MapPoint(latitude=0, longitude=10)
    view.zoom = 3.5
    widget.activateWindow()
    widget.map.setFocus()
    qtbot.waitUntil(widget.map.hasFocus)
    for key in (Qt.Key.Key_Plus, Qt.Key.Key_Up, Qt.Key.Key_Up):  # the last one again
        qtbot.keyClick(widget.map, key)
        assert widget.root.property("zoom") == 4
        assert widget.root.property("latitude") == pytest.approx(0)
    # as macOS computes the place after a move north
    widget.root.viewportMoved.emit(10, 10.000000000000004, 4)
    assert len(events) == 1  # the moves north, which the app took back, aren't reported


def test_map_of_the_world_keeps_the_longitude_chosen_in_the_middle(qtbot: QtBot) -> None:
    view = MapView(
        background=None,
        points=[MapPoint(latitude=0, longitude=lon) for lon in (-80, 0, 100, 140)],
    )
    widget = _shown_map(qtbot, view)
    assert widget.root.property("longitude") == pytest.approx(30)
    view.world_longitude = 160
    assert widget.root.property("longitude") == pytest.approx(160)
    # a filter leaves other points, still all around the world
    view.points = [MapPoint(latitude=0, longitude=lon) for lon in (-100, 20, 90)]
    assert widget.root.property("longitude") == pytest.approx(160)
    zoom = widget.root.property("zoom")
    widget.resize(2 * widget.width(), widget.height())
    qtbot.waitUntil(lambda: widget.root.property("zoom") > zoom)
    assert widget.root.property("longitude") == pytest.approx(160)
    view.zoom = 3
    assert widget.root.property("longitude") == pytest.approx(160)
    view.center = MapPoint(latitude=0, longitude=10)
    view.center = None
    assert widget.root.property("longitude") == pytest.approx(160)
    # a filter leaves points close to each other: the map fits them alone
    view.points = [MapPoint(latitude=0, longitude=lon) for lon in (100, 140)]
    assert widget.root.property("longitude") == pytest.approx(120)


def test_an_unloaded_qml_map_reports_a_deployment_error(qtbot: QtBot) -> None:
    widget = QMap("ComposeUI test", None)
    qtbot.addWidget(widget)
    widget.map.setSource(QUrl())
    with pytest.raises(RuntimeError, match="Cannot load the Qt Location map"):
        _ = widget.root


@pytest.fixture
def _destroyed_map() -> Iterator[None]:
    """Destroy the test's map once `qtbot` closed it, before the next test.

    `qtbot` deletes it later, once an event loop runs, which the next tests may never do. The map
    would then ask the server for the tiles left, now stopped, for about 30 s: Qt's warning fails
    the test that runs by then.
    """
    yield
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@contextmanager
def _tile_server(color: str, asked: list[str] | None = None) -> Generator[TileServer, None, None]:
    """Serve tiles of one color on this machine; add the paths asked for to `asked`."""
    paths = [] if asked is None else asked
    image = QImage(256, 256, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    content = QByteArray()
    buffer = QBuffer(content)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # PySide takes a text, not the bytes of its stubs
    image.save(buffer, "PNG")  # type: ignore[call-overload]  # ty: ignore[no-matching-overload]
    tile = bytes(content.data())

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            is_tile = re.fullmatch(r"/maps/\d+/\d+/\d+\.png\?key=a1", self.path) is not None
            self.send_response(200 if is_tile else 404)
            self.end_headers()
            if is_tile:
                self.wfile.write(tile)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            address = f"http://127.0.0.1:{server.server_port}/maps/{{z}}/{{x}}/{{y}}.png?key=a1"
            yield TileServer(address, attribution=f"© <b>{color}</b>")
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.usefixtures("_destroyed_map")
def test_a_map_shows_the_tiles_of_its_server_not_those_kept_of_another(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(qmap, "_tiles_cache", lambda: tmp_path)
    with _tile_server("#ff0000") as red, _tile_server("#0000ff") as blue:
        view = MapView(center=MapPoint(latitude=0, longitude=0), zoom=3, background=red)
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        widget = view.renderer.qt_object
        assert isinstance(widget, QMap)
        qtbot.addWidget(widget)
        widget.resize(640, 440)
        widget.show()

        def shows(color: str) -> None:
            image = widget.map.grabFramebuffer()
            assert image.pixelColor(widget.map.rect().center()).name() == color
            label = widget.root.findChild(QObject, "attributionLabel")
            assert label is not None
            assert label.property("text") == f"© <b>{color}</b>"

        qtbot.waitUntil(lambda: shows("#ff0000"), timeout=20_000)
        view.background = blue
        qtbot.waitUntil(lambda: shows("#0000ff"), timeout=20_000)


@pytest.mark.usefixtures("_destroyed_map")
def test_a_map_shows_the_countries_when_its_tile_server_does_not_answer(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(qmap, "_tiles_cache", lambda: tmp_path)
    asked: list[str] = []
    with _tile_server("#ff0000", asked) as red:
        # without its key, the server refuses each tile
        refused = TileServer(red.address.replace("?key=a1", ""), attribution="© Example")
        view = MapView(zoom=4, center=MapPoint(latitude=47, longitude=2), background=refused)
        view.render(RendererType.QT)
        assert isinstance(view.renderer, QtWidgetRenderer)
        widget = view.renderer.qt_object
        assert isinstance(widget, QMap)
        qtbot.addWidget(widget)
        widget.resize(640, 440)
        widget.show()

        def shows_the_land() -> None:
            assert len(asked) > 0
            image = widget.map.grabFramebuffer()
            assert image.pixelColor(widget.map.rect().center()).name() == "#d3d9e0"

        qtbot.waitUntil(shows_the_land, timeout=20_000)


def test_a_map_shows_the_countries_on_the_sea_without_a_line_at_the_date_line(
    qtbot: QtBot,
) -> None:
    view = MapView(zoom=4, center=MapPoint(latitude=47, longitude=2), background=CountryOutlines())
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 440)
    widget.show()

    def middle() -> QColor:
        return widget.map.grabFramebuffer().pixelColor(widget.map.rect().center())

    def shows(color: str) -> None:
        assert middle().name() == color

    qtbot.waitUntil(lambda: shows("#d3d9e0"))
    view.center = MapPoint(latitude=40, longitude=-40)
    qtbot.waitUntil(lambda: shows("#eef2f6"))
    view.center = MapPoint(latitude=67.5, longitude=180)

    def shows_the_land_without_a_border() -> None:
        assert middle().red() < 230

    qtbot.waitUntil(shows_the_land_without_a_border)
    view.background = None
    view.center = MapPoint(latitude=47, longitude=2)
    qtbot.waitUntil(lambda: shows("#ffffff"))


def test_a_map_changes_its_background_from_the_user_s_move(qtbot: QtBot) -> None:
    view = MapView(zoom=4, center=MapPoint(latitude=47, longitude=2), background=None)
    view.viewport_changed.connect(lambda: setattr(view, "background", CountryOutlines()))
    view.render(RendererType.QT)
    assert isinstance(view.renderer, QtWidgetRenderer)
    widget = view.renderer.qt_object
    assert isinstance(widget, QMap)
    qtbot.addWidget(widget)
    widget.resize(640, 440)
    widget.show()
    widget.map.setFocus()
    widget.activateWindow()
    qtbot.waitUntil(widget.map.hasFocus)
    qtbot.keyClick(widget.map, Qt.Key.Key_Plus)

    def shows_the_land_at_the_new_zoom() -> None:
        image = widget.map.grabFramebuffer()
        assert image.pixelColor(widget.map.rect().center()).name() == "#d3d9e0"
        assert widget.root.property("zoom") == 5

    qtbot.waitUntil(shows_the_land_at_the_new_zoom)
    assert view.zoom == 5
