"""A push button with an icon file, which can show the icon alone."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QEvent, QPointF, QRectF, Qt
from qtpy.QtGui import QIcon, QPainter, QPalette, QPixmap
from qtpy.QtWidgets import QPushButton
from typing_extensions import override

from composeui.qtcore.widgets.qplaintext import plain_title, plain_tool_tip

if TYPE_CHECKING:
    from qtpy.QtGui import QColor


class QIconButton(QPushButton):
    """A `QPushButton` showing an image file before its text, or alone.

    An SVG is drawn in the button's text color, as on the web, so it follows the theme and
    a danger button's red: only its shape counts. Any other image shows as it is. With the
    icon alone, the text names the button: its tooltip, unless it has one, and its name to
    a screen reader. A file that can't be read shows the text.
    """

    def __init__(self) -> None:
        super().__init__()
        self._text = ""
        self._icon_file: str | None = None
        self._icon_only = False
        self._tool_tip = ""

    def show_text(self, text: str) -> None:
        self._text = text
        self._show_label()

    def show_icon_file(self, icon_file: str | None) -> None:
        self._icon_file = icon_file
        if icon_file is not None and _is_svg(icon_file):
            self._tint_icon(icon_file)
        else:
            self.setIcon(QIcon() if icon_file is None else QIcon(icon_file))
        self._show_label()

    def show_icon_only(self, *, icon_only: bool) -> None:
        self._icon_only = icon_only
        self._show_label()

    def show_tool_tip(self, tool_tip: str) -> None:
        self._tool_tip = tool_tip
        self._show_label()

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # a theme's light or dark text, or a danger button's style sheet
        icon_file = self._icon_file
        if (
            event.type() in {QEvent.Type.PaletteChange, QEvent.Type.StyleChange}
            and icon_file is not None
            and _is_svg(icon_file)
        ):
            self._tint_icon(icon_file)

    def _tint_icon(self, svg_file: str) -> None:
        # the enabled text's, also while disabled: Qt draws the icon disabled from it
        color = self.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
        self.setIcon(_tinted(svg_file, color, self))

    def _show_label(self) -> None:
        alone = self._icon_only and not self.icon().isNull()
        self.setText("" if alone else plain_title(self._text))
        self.setToolTip(plain_tool_tip(self._tool_tip or (self._text if alone else "")))
        # the text's own without one
        self.setAccessibleName(self._text if alone else "")


def _is_svg(icon_file: str) -> bool:
    return icon_file.lower().endswith(".svg")


def _tinted(svg_file: str, color: QColor, button: QPushButton) -> QIcon:
    """Draw the shape of `svg_file` in `color`, at `button`'s icon size and pixel density.

    A null icon for a file that can't be read.
    """
    pixmap = QIcon(svg_file).pixmap(button.iconSize(), button.devicePixelRatioF())
    if pixmap.isNull():
        return QIcon()
    shape = QPixmap(pixmap.size())
    # before painting: the image's pixels then cover the whole shape on a scaled screen
    shape.setDevicePixelRatio(pixmap.devicePixelRatio())
    shape.fill(Qt.GlobalColor.transparent)
    painter = QPainter(shape)
    painter.drawPixmap(0, 0, pixmap)
    # the color where the image is drawn, at its opacity
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(QRectF(QPointF(), shape.deviceIndependentSize()), color)
    painter.end()
    return QIcon(shape)
