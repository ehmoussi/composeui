"""A Qt Location map embedded in a Widgets layout, without a browser engine."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from qtpy.QtCore import QObject, QStandardPaths, Qt, QUrl, Slot
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtQuickWidgets import QQuickWidget
from qtpy.QtWidgets import QLabel, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core._views.mapareas import area_at
from composeui.core._views.mapbackground import TileServer
from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qmapareas import QMapAreas, QMapCountries
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from qtpy.QtGui import QResizeEvent
    from qtpy.QtQuick import QQuickItem

    from composeui.core._views.mapareas import MapArea
    from composeui.core._views.mapbackground import MapBackground


def _tiles_folder(address: str) -> str:
    """Get where Qt keeps the tiles of this address on the disk, apart from another server's."""
    return str(_tiles_cache() / hashlib.blake2b(address.encode(), digest_size=8).hexdigest())


def _tiles_cache() -> Path:
    caches = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericCacheLocation)
    return Path(caches) / "composeui" / "tiles"


class _MapCanvas(QQuickWidget):
    resized = QtSignal()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class _AreaFinder(QObject):
    """What the QML asks for the area under the pointer."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.areas: Sequence[MapArea] = []

    @Slot(float, float, result=int)
    def areaAt(self, latitude: float, longitude: float) -> int:  # noqa: N802 (called from QML)
        index = area_at(self.areas, latitude, longitude)
        return -1 if index is None else index


class QMap(QWidget):
    """A title above a Qt Location map with a single canvas for its points, a legend under it.

    The legend shows the colors of the points' values, and hides when they have none. The areas
    have their own, over it.
    """

    viewport_moved = QtSignal(float, float, float)
    #: the latitude and the longitude of a click, and the index of the point under it, -1 for none
    clicked = QtSignal(float, float, int)
    #: `configure` came while the component reported one of the two: call it again now
    left_component = QtSignal()
    _leaving = QtSignal()

    def __init__(self, user_agent: str, background: MapBackground | None) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title: QLabel = plain_label()
        layout.addWidget(self.title)
        self.map = _MapCanvas()
        self.map.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.map.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        layout.addWidget(self.map)
        self.area_legend = QColorLegend()
        self.area_legend.setVisible(False)
        layout.addWidget(self.area_legend)
        self.legend = QColorLegend()
        self.legend.setVisible(False)
        layout.addWidget(self.legend)
        self._finder = _AreaFinder(self)
        self.map.rootContext().setContextProperty("areaFinder", self._finder)
        #: the reports of the component that callbacks are handling: one can open a dialog
        self._reports = 0
        self._is_late = False
        self._leaving.connect(self.left_component, Qt.ConnectionType.QueuedConnection)
        self._settings: tuple[str, MapBackground | None] | None = None
        self.configure(user_agent, background)

    def configure(self, user_agent: str, background: MapBackground | None) -> bool:
        """Load the component with its tile settings, which Qt's plugin reads only once.

        Return whether it loaded the component again, which then shows no point and no area. While
        the component reports a move or a click, it waits: see `left_component`.
        """
        if self._settings == (user_agent, background):
            return False
        if self._reports > 0:
            # Qt aborts when a component goes while its QML runs
            self._is_late = True
            return False
        self._settings = (user_agent, background)
        self.map.setSource(QUrl())
        self.map.rootContext().setContextProperty("mapUserAgent", user_agent)
        if isinstance(background, TileServer):
            address = background.address
            for name in "zxy":
                address = address.replace(f"{{{name}}}", f"%{name}")
            self.map.setInitialProperties(
                {
                    "tilesAddress": address,
                    "tilesFolder": _tiles_folder(background.address),
                    "attribution": background.attribution,
                }
            )
        else:
            self.map.setInitialProperties({})
        self.map.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("map.qml"))))
        self.root.viewportMoved.connect(self._report_viewport)
        self.root.clicked.connect(self._report_click)
        # also under the tiles: they show until the tiles come, or when the server doesn't answer
        self._countries = None if background is None else QMapCountries(self.root)
        self.areas = QMapAreas(self.root)
        return True

    def _report_viewport(self, latitude: float, longitude: float, zoom: float) -> None:
        with self._reporting():
            self.viewport_moved.emit(latitude, longitude, zoom)

    def _report_click(self, latitude: float, longitude: float, index: int) -> None:
        with self._reporting():
            self.clicked.emit(latitude, longitude, index)

    @contextmanager
    def _reporting(self) -> Generator[None, None, None]:
        self._reports += 1
        try:
            yield
        finally:
            self._reports -= 1
            if self._reports == 0 and self._is_late:
                self._is_late = False
                self._leaving.emit()

    def show_areas(self, areas: Sequence[MapArea], colors: Sequence[str]) -> None:
        """Paint the areas in their colors, and show their texts under the pointer."""
        self._finder.areas = areas
        texts = [area.text for area in areas]
        self.root.setProperty("areaTexts", texts if any(texts) else [])
        self.areas.show_areas(areas, colors)

    @property
    def root(self) -> Any:
        """Get the map's QML root after loading its component."""
        root: Optional[QQuickItem] = self.map.rootObject()  # None when the QML failed
        if root is None:
            message = "; ".join(error.toString() for error in self.map.errors())
            message = f"Cannot load the Qt Location map: {message}"
            raise RuntimeError(message)
        return root
