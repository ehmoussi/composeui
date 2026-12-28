"""A Qt Location map embedded in a Widgets layout, without a browser engine."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from qtpy.QtCore import Qt, QUrl
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtQuickWidgets import QQuickWidget
from qtpy.QtWidgets import QLabel, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.qtcore.widgets.qcolorlegend import QColorLegend
from composeui.qtcore.widgets.qplaintext import plain_label

if TYPE_CHECKING:
    from qtpy.QtGui import QResizeEvent
    from qtpy.QtQuick import QQuickItem


class _MapCanvas(QQuickWidget):
    resized = QtSignal()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class QMap(QWidget):
    """A title above a Qt Location map with a single canvas for its points, a legend under it.

    The legend shows the colors of the points' values, and hides when they have none.
    """

    viewport_moved = QtSignal(float, float, float)
    #: the latitude and the longitude of a click, and the index of the point under it, -1 for none
    clicked = QtSignal(float, float, int)

    def __init__(self, user_agent: str, *, tiles: bool) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title: QLabel = plain_label()
        layout.addWidget(self.title)
        self.map = _MapCanvas()
        self.map.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.map.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        layout.addWidget(self.map)
        self.legend = QColorLegend()
        self.legend.setVisible(False)
        layout.addWidget(self.legend)
        self._settings: tuple[str, bool] | None = None
        self.configure(user_agent, tiles=tiles)

    def configure(self, user_agent: str, *, tiles: bool) -> bool:
        """Load the component with its tile settings, which Qt's plugin reads only once.

        Return whether it loaded the component again, which then shows no point.
        """
        if self._settings == (user_agent, tiles):
            return False
        self._settings = (user_agent, tiles)
        self.map.setSource(QUrl())
        self.map.rootContext().setContextProperty("mapUserAgent", user_agent)
        self.map.setInitialProperties({"tiles": tiles})
        self.map.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("map.qml"))))
        self.root.viewportMoved.connect(self.viewport_moved)
        self.root.clicked.connect(self.clicked)
        return True

    @property
    def root(self) -> Any:
        """Get the map's QML root after loading its component."""
        root: Optional[QQuickItem] = self.map.rootObject()  # None when the QML failed
        if root is None:
            message = "; ".join(error.toString() for error in self.map.errors())
            message = f"Cannot load the Qt Location map: {message}"
            raise RuntimeError(message)
        return root
