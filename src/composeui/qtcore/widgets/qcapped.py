"""The size hint of a widget that scrolls within itself, capped by its view's most height."""

from __future__ import annotations

from qtpy.QtCore import QSize, Qt
from qtpy.QtWidgets import QTextBrowser, QWidget
from typing_extensions import override

#: dynamic properties of a widget that scrolls within itself: whether a view's most height
#: caps it, and the vertical alignment of the row that holds it
CAPPED = "composeuiCapped"
ROW_ALIGNMENT = "composeuiRowAlignment"


def capped_hint(widget: QWidget, hint: QSize) -> QSize:
    """Get the size hint of `widget`: in a row, once capped, its most height.

    A row places a capped widget with its alignment, not centred, and Qt then gives it its
    size hint: the most height, so that it is as tall as its cap when the row is taller.
    """
    if widget.property(CAPPED) and widget.property(ROW_ALIGNMENT) is not None:
        return QSize(hint.width(), widget.maximumHeight())
    return hint


def place_in_row(widget: QWidget) -> None:
    """Place `widget`, which scrolls within itself, in its row, if it is in one.

    As tall as the row; capped, where the row puts its other views, not centred, and as tall
    as its size hint, its most height (`capped_hint`).
    """
    alignment = widget.property(ROW_ALIGNMENT)
    parent = widget.parentWidget()
    layout = None if parent is None else parent.layout()
    if alignment is not None and layout is not None:
        layout.setAlignment(widget, row_alignment(widget, Qt.AlignmentFlag(alignment)))


def row_alignment(widget: QWidget, alignment: Qt.AlignmentFlag) -> Qt.AlignmentFlag:
    """Get the alignment of `widget`, which scrolls within itself, in a row of `alignment`."""
    return alignment if widget.property(CAPPED) else Qt.AlignmentFlag(0)


class QCappedTextBrowser(QTextBrowser):
    """A `QTextBrowser` as tall as its most height when capped in a row (`capped_hint`)."""

    @override
    def sizeHint(self) -> QSize:
        return capped_hint(self, super().sizeHint())
