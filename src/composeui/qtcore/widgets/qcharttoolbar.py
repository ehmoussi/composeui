"""The buttons over a chart: how a drag acts, the way back from a zoom, and its image."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QEvent, QSize, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QIcon, QPalette, QPixmap
from qtpy.QtWidgets import QButtonGroup, QHBoxLayout, QToolButton, QWidget
from typing_extensions import assert_never, override

from composeui.core._toolicons import TOOL_ICONS
from composeui.core.view import DragMode
from composeui.qtcore.widgets.qplaintext import plain_tool_tip

if TYPE_CHECKING:
    from qtpy.QtGui import QColor

    from composeui.qtcore.widgets.qplotbox import QPlotBox

#: the height that the buttons take over a chart, in pixels
TOOLBAR_HEIGHT = 29
_ICON_SIZE = 16


class QChartToolbar(QWidget):
    """The buttons over a chart, each an icon that its tooltip names.

    `saves` shows Save Image, and `moves` the buttons of a chart that the user zooms.
    """

    #: the user chose what a drag does: a `DragMode`
    mode_chosen = QtSignal(object)
    #: the user asked for all the data again
    reset_requested = QtSignal()
    #: the user asked for the chart's image
    save_requested = QtSignal()

    def __init__(self, parent: QWidget | None = None, *, moves: bool, saves: bool) -> None:
        super().__init__(parent)
        self._icons: dict[QToolButton, str] = {}
        self.setFixedHeight(TOOLBAR_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(2)
        self.zoom_button = self._add_button(layout, "zoom", shown=moves)
        self.pan_button = self._add_button(layout, "pan", shown=moves)
        self.reset_button = self._add_button(layout, "reset", shown=moves)
        self.save_button = self._add_button(layout, "save", shown=saves)
        layout.addStretch()
        modes = QButtonGroup(self)
        for button in (self.zoom_button, self.pan_button):
            button.setCheckable(True)
            modes.addButton(button)
        self.zoom_button.clicked.connect(lambda: self.mode_chosen.emit(DragMode.ZOOM))
        self.pan_button.clicked.connect(lambda: self.mode_chosen.emit(DragMode.PAN))
        self.reset_button.setEnabled(False)  # nothing to undo yet
        self.reset_button.clicked.connect(self.reset_requested.emit)
        self.save_button.clicked.connect(self.save_requested.emit)
        self._draw_icons()

    def _add_button(self, layout: QHBoxLayout, icon: str, *, shown: bool) -> QToolButton:
        button = QToolButton(self)
        button.setAutoRaise(True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        button.setVisible(shown)
        layout.addWidget(button)
        self._icons[button] = icon
        return button

    @staticmethod
    def name_button(button: QToolButton, text: str) -> None:
        """Name a button by its tooltip, and to a screen reader."""
        button.setToolTip(plain_tool_tip(text))
        button.setAccessibleName(text)

    def serve(self, box: QPlotBox) -> None:
        """Act on a plot's view, and show its state: also what its context menu changes."""
        self.mode_chosen.connect(box.set_drag_mode)
        self.reset_requested.connect(box.autoRange)
        box.mode_changed.connect(self.show_mode)
        box.sigStateChanged.connect(self._show_zoomed)
        self.show_mode(DragMode.PAN)  # pyqtgraph's own

    def _show_zoomed(self, box: QPlotBox) -> None:
        """Offer the way back to all the data only when the plot shows a part of it."""
        self.reset_button.setEnabled(box.is_zoomed)

    def show_mode(self, mode: DragMode) -> None:
        """Show which of the two a drag does."""
        if mode is DragMode.ZOOM:
            self.zoom_button.setChecked(True)
        elif mode is DragMode.PAN:
            self.pan_button.setChecked(True)
        else:
            assert_never(mode)

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # a theme's light or dark text
        if event.type() in {QEvent.Type.PaletteChange, QEvent.Type.StyleChange}:
            self._draw_icons()

    def _draw_icons(self) -> None:
        color = self.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
        for button, name in self._icons.items():
            button.setIcon(_tool_icon(name, color, self.devicePixelRatioF()))


def _tool_icon(name: str, color: QColor, ratio: float) -> QIcon:
    """Draw a tool's icon in `color`, for a screen of `ratio` pixels per point."""
    side = round(_ICON_SIZE * ratio)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}" height="{side}"'
        f' viewBox="0 0 24 24" fill="none" stroke="{color.name()}" stroke-width="2"'
        f' stroke-linecap="round" stroke-linejoin="round">{TOOL_ICONS[name]}</svg>'
    )
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode())
    pixmap.setDevicePixelRatio(ratio)
    return QIcon(pixmap)
