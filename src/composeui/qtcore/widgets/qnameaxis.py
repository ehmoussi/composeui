"""A chart's axis that shows names, such as categories, each at its index."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import pyqtgraph as pg
from qtpy.QtGui import QFontMetricsF, QPainterPath
from qtpy.QtWidgets import QApplication
from typing_extensions import override

from composeui.core.view import ChartView

if TYPE_CHECKING:
    from collections.abc import Sequence

    from qtpy.QtCore import QRectF


class NameAxis(pg.AxisItem):  # type: ignore[misc,no-any-unimported]
    """An axis of names or, without any, of pyqtgraph's numbers.

    Along the bottom, it writes the names that have room: pyqtgraph writes each one that
    `setTicks` gives, over the next. It asks for them again at each new size or range.
    """

    #: the names, each at its index
    _names: Sequence[str] = ()
    #: one name in how many is written
    _step = 1

    def set_names(self, names: Sequence[str]) -> None:
        """Show `names`, or numbers without any."""
        self.prepareGeometryChange()  # its room depends on them: Qt clears the old one
        had_names, self._names = len(self._names) > 0, names
        self.setTicks(None)  # draws the axis again
        if had_names != (len(names) > 0):
            self.updateAutoSIPrefix()

    @override
    def updateAutoSIPrefix(self) -> None:
        """Write the unit in the multiple that suits the numbers, or as it is with names.

        pyqtgraph would pick it by the names' indexes: "(mkm)" for a single one, at 0.
        """
        if len(self._names) == 0:
            super().updateAutoSIPrefix()
            return
        self.autoSIPrefixScale, self.labelUnitPrefix = 1.0, ""
        self._updateLabel()

    @override
    def boundingRect(self) -> QRectF:
        """Get the axis' room: along the bottom, with names, as wide as the whole plot.

        pyqtgraph leaves out a text that passes this. The first name can be wider than the room
        before its place, over the empty corner under the left axis.
        """
        rect: QRectF = super().boundingRect()
        plot = self.parentItem()
        if self.orientation != "bottom" or len(self._names) == 0 or plot is None:
            return rect
        whole = self.mapRectFromParent(plot.boundingRect())
        rect.setLeft(min(rect.left(), whole.left()))
        rect.setRight(max(rect.right(), whole.right()))
        return rect

    @override
    def shape(self) -> QPainterPath:
        """Get where the axis takes the mouse: not over the other axes, unlike its names."""
        path = QPainterPath()
        path.addRect(super().boundingRect())
        return path

    @override
    def tickValues(
        self, minVal: float, maxVal: float, size: float
    ) -> list[tuple[Any, list[float]]]:
        if len(self._names) == 0:
            return super().tickValues(minVal, maxVal, size)  # type: ignore[no-any-return]
        low, high = sorted((minVal, maxVal))
        shown = range(max(math.ceil(low), 0), min(math.floor(high) + 1, len(self._names)))
        self._step = 1
        if self.orientation == "bottom" and len(shown) > 1:
            metrics = QFontMetricsF(self.style["tickFont"] or QApplication.font())
            width = max(metrics.horizontalAdvance(self._names[index]) for index in shown)
            self._step = ChartView.name_step(
                width + metrics.averageCharWidth(), size / (high - low), len(shown)
            )
        return [(None, [float(index) for index in shown])]

    @override
    def tickStrings(
        self, values: list[float], scale: float, spacing: float
    ) -> list[str] | list[str | None]:
        if len(self._names) == 0:
            return super().tickStrings(values, scale, spacing)  # type: ignore[no-any-return]
        # counted from the first name of all, so that a move keeps the same. None for a name
        # left out: pyqtgraph takes as long to measure an empty text as a name
        return [
            self._names[int(value)] if int(value) % self._step == 0 else None for value in values
        ]
