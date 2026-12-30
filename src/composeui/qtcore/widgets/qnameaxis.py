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
    """An axis of names or, without any, of numbers, written as the web writes them.

    Along the bottom, it writes the texts that have room: pyqtgraph writes each name that
    `setTicks` gives, and each number of its first level of ticks, over the next. It asks for
    them again at each new size or range.
    """

    #: the names, each at its index
    _names: Sequence[str] = ()
    #: one name in how many is written
    _step = 1
    #: between the numbers of the first level of ticks, the widest
    _first_spacing: float | None = None

    def set_names(self, names: Sequence[str]) -> None:
        """Show `names`, or numbers without any."""
        self.prepareGeometryChange()  # its room depends on them: Qt clears the old one
        had_names, self._names = len(self._names) > 0, names
        self.setTicks(None)  # draws the axis again
        if had_names != (len(names) > 0):
            self.updateAutoSIPrefix()

    @override
    def updateAutoSIPrefix(self) -> None:
        """Write the unit as the app gives it, and the numbers in that unit.

        pyqtgraph would put a prefix before any unit, which is wrong for most: 5,000 m² as
        5 km², 40,000 kPa as 40 kkPa. Without a unit, a linear axis keeps pyqtgraph's factor
        beside its title. An axis of names gets none, which would come from the names' indexes,
        nor a log axis, whose numbers have powers of 10 of their own.
        """
        if self.labelUnits == "" and len(self._names) == 0 and not self.logMode:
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
            levels: list[tuple[Any, list[float]]] = super().tickValues(minVal, maxVal, size)
            self._first_spacing = levels[0][0] if len(levels) > 0 else None
            return levels
        low, high = sorted((minVal, maxVal))
        shown = range(max(math.ceil(low), 0), min(math.floor(high) + 1, len(self._names)))
        self._step = 1
        if self.orientation == "bottom" and len(shown) > 1:
            names = [self._names[index] for index in shown]
            self._step = self._step_of(names, size / (high - low))
        return [(None, [float(index) for index in shown])]

    @override
    def tickStrings(
        self, values: list[float], scale: float, spacing: float
    ) -> list[str] | list[str | None]:
        if len(self._names) == 0:
            return self._number_strings(values, scale, spacing)
        # counted from the first name of all, so that a move keeps the same. None for a name
        # left out: pyqtgraph takes as long to measure an empty text as a name
        return [
            self._names[int(value)] if int(value) % self._step == 0 else None for value in values
        ]

    def _number_strings(
        self, values: list[float], scale: float, spacing: float
    ) -> list[str] | list[str | None]:
        """Get the texts of a level of ticks, by the factor beside a title without a unit.

        With the end of the range: a level's largest number alone could write one level with
        powers of 10, not another.
        """
        ends = max(abs(end) for end in self.range)
        numbers = [value * scale for value in (*values, ends)]
        texts = ChartView.number_texts(numbers, is_log=False)[:-1]
        low, high = self.range
        apart = 0.0 if low == high else spacing * self.size().width() / abs(high - low)
        if self.orientation != "bottom" or len(texts) == 0 or apart == 0:
            return texts  # as many as there are, or not laid out yet
        step = self._step_of(texts, apart)
        if step == 1:
            return texts
        # the numbers of the next levels are between the first level's: no room for them either
        is_first = spacing == self._first_spacing
        return [
            text if is_first and round(value / spacing) % step == 0 else None
            for value, text in zip(values, texts)
        ]

    def _step_of(self, texts: list[str], apart: float) -> int:
        """Get one text in how many has room, each `apart` pixels from the next."""
        metrics = QFontMetricsF(self.style["tickFont"] or QApplication.font())
        width = max(metrics.horizontalAdvance(text) for text in texts)
        return ChartView.name_step(width + metrics.averageCharWidth(), apart, len(texts))
